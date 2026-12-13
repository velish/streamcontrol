#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import array, math, logging, tempfile, json, os, re, subprocess, sys, configparser, base64, shutil, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import game_icons
from version import VERSION
from PySide6.QtCore import Qt, QTimer, QProcess, QLockFile, QSignalBlocker, QByteArray, Signal, QUrl, QProcessEnvironment
from PySide6.QtGui import QIcon, QPixmap, QPainter, QPen, QColor, QPalette, QDesktopServices
from PySide6.QtWidgets import (QApplication,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QSlider,QCheckBox,QPushButton,QScrollArea,QSystemTrayIcon,QMenu,QComboBox,QMessageBox,QLineEdit,QToolButton,QTabWidget,QFileDialog,QInputDialog,QFrame,QGroupBox,QSizePolicy,QProgressBar,QColorDialog,QStyleFactory,QStyle,QStyleOptionSlider)

class VolumeSlider(QSlider):
    committed = Signal()
    def __init__(self, *args):
        super().__init__(*args)
        self._track_drag = False
        self.sliderReleased.connect(self.committed.emit)
    def _position(self, event):
        opt=QStyleOptionSlider(); self.initStyleOption(opt)
        groove=self.style().subControlRect(QStyle.ComplexControl.CC_Slider,opt,QStyle.SubControl.SC_SliderGroove,self)
        handle=self.style().subControlRect(QStyle.ComplexControl.CC_Slider,opt,QStyle.SubControl.SC_SliderHandle,self)
        span=max(1,groove.width()-handle.width())
        x=round(event.position().x()-groove.x()-(handle.width()-1)/2)
        return QStyle.sliderValueFromPosition(self.minimum(),self.maximum(),max(0,min(span,x)),span,opt.upsideDown)
    def mousePressEvent(self,event):
        opt=QStyleOptionSlider(); self.initStyleOption(opt)
        handle=self.style().subControlRect(QStyle.ComplexControl.CC_Slider,opt,QStyle.SubControl.SC_SliderHandle,self)
        if event.button()==Qt.MouseButton.LeftButton and not handle.contains(event.position().toPoint()):
            self.setFocus(); self._track_drag=True; self.setSliderDown(True)
            self.setSliderPosition(self._position(event)); event.accept(); return
        super().mousePressEvent(event)
    def mouseMoveEvent(self,event):
        if self._track_drag:
            self.setSliderPosition(self._position(event)); event.accept(); return
        super().mouseMoveEvent(event)
    def mouseReleaseEvent(self,event):
        if self._track_drag and event.button()==Qt.MouseButton.LeftButton:
            self.setSliderPosition(self._position(event)); self._track_drag=False
            self.setSliderDown(False); event.accept(); return
        super().mouseReleaseEvent(event)
    def keyPressEvent(self,event):
        before=self.value(); super().keyPressEvent(event)
        if self.value()!=before: self.committed.emit()
    def wheelEvent(self,event):
        before=self.value(); super().wheelEvent(event)
        if self.value()!=before: self.committed.emit()

STATE=Path(os.environ.get('XDG_STATE_HOME',Path.home()/'.local/state'))/'wireplumber/stream-properties'
CONFIG=Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))/'streamcontrol/settings.json'
def pactl(*args):
    return subprocess.check_output(['pactl',*map(str,args)],text=True,timeout=2,stderr=subprocess.PIPE,env={**os.environ,'LC_ALL':'C'})
def device_state(kind, name):
    # pactl text percentages are the same units as the desktop mixer.
    volume = pactl('get-'+kind+'-volume', name)
    values = [int(v) for v in re.findall(r'/\s*(\d+)\s*%', volume)]
    if not values: raise ValueError('No volume percentages returned for '+name)
    mute = pactl('get-'+kind+'-mute', name).strip().lower()
    return {'volume':max(values), 'mute':mute.endswith('yes')}

def streams(): return json.loads(pactl('-f','json','list','sink-inputs'))
def key(s):
    p=s.get('properties',{}); role=p.get('media.role','')
    if role.lower() in ('notification','event'): return 'media.role:'+role
    for k in ('application.name','application.id','application.process.binary','media.name'):
        if p.get(k): return k+':'+p[k]
    return None

def identity_name(k):
    return re.sub(r'\.exe$', '', k.split(':',1)[-1], flags=re.I).casefold().strip()

def atomic_json(path, value):
    atomic_bytes(path, json.dumps(value,indent=2,allow_nan=False).encode('utf-8'))

def replace_files(changes, rollback):
    """Snapshot every target before writing; recover on ordinary exceptions."""
    rollback.mkdir(parents=True, exist_ok=False)
    originals={}
    for i,target in enumerate(changes):
        original=rollback/str(i)
        if target.exists(): shutil.copy2(target,original)
        originals[target]=original
    atomic_json(rollback/'manifest.json',{str(t):str(o.name) for t,o in originals.items()})
    touched=[]
    try:
        for target,raw in changes.items():
            touched.append(target); atomic_bytes(target,raw)
            if target.read_bytes()!=raw: raise IOError('Verification failed: '+str(target))
    except Exception as error:
        failures=[]
        for target in reversed(touched):
            try:
                original=originals[target]
                if original.exists(): atomic_bytes(target,original.read_bytes())
                else: target.unlink(missing_ok=True)
            except Exception as e: failures.append(str(e))
        if failures: raise RuntimeError('Rollback incomplete: '+str(rollback)+'; '+'; '.join(failures)) from error
        raise

def atomic_bytes(target,raw):
    target.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.streamcontrol-',dir=target.parent)
    try:
        with os.fdopen(fd,'wb') as f: f.write(raw); f.flush(); os.fsync(f.fileno())
        os.replace(name,target)
    finally:
        Path(name).unlink(missing_ok=True)

def run_reversible(steps):
    completed=[]
    try:
        for forward,undo in steps:
            completed.append(undo); forward()
    except Exception as error:
        failures=[]
        for undo in reversed(completed):
            try: undo()
            except Exception as e: failures.append(str(e))
        if failures: raise RuntimeError('Profile rollback incomplete: '+'; '.join(failures)) from error
        raise

def saved():
    result={}
    if not STATE.exists(): return result
    for line in STATE.read_text().splitlines():
        if not line.startswith('Output/Audio:') or '=' not in line: continue
        k,v=line.split('=',1); k=k[len('Output/Audio:'):].replace(r'\s',' ')
        try:
            d=json.loads(v); ch=d.get('channelVolumes',[])
            if ch: result[k]={'volume':round(max(ch)**(1/3)*100),'mute':bool(d.get('mute',False))}
        except (ValueError,TypeError): continue
    return result

def available(d):
    port=d.get("active_port"); port=port.get("name") if isinstance(port,dict) else port
    ports=d.get("ports",[])
    if isinstance(ports,dict): ports=[dict(v,name=k) for k,v in ports.items()]
    return not any(x.get("name")==port and str(x.get("availability",x.get("available",""))).lower() in ("no","not available","unavailable") for x in ports)

def live(s):
    vals=[v['value'] for v in s.get('volume',{}).values() if isinstance(v,dict) and 'value' in v]
    return {'volume':round(max(vals,default=65536)/65536*100),'mute':bool(s.get('mute'))}

def visibility_icon(hidden, color):
    pix=QPixmap(24,24); pix.fill(Qt.GlobalColor.transparent)
    painter=QPainter(pix); painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(color, 1.8)); painter.drawEllipse(3,7,18,10); painter.drawEllipse(9,9,6,6)
    if not hidden: painter.drawLine(3,3,21,21)
    painter.end(); return QIcon(pix)

def desktop_icons():
    result={}
    roots=[Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local/share'))]+[Path(x) for x in os.environ.get('XDG_DATA_DIRS','/usr/local/share:/usr/share').split(':')]
    for root in roots:
        for path in (root/'applications').rglob('*.desktop'):
            try:
                c=configparser.ConfigParser(interpolation=None,strict=False); c.read(path,encoding='utf-8'); d=c['Desktop Entry']; icon=d.get('Icon','')
                if icon:
                    for alias in (path.stem,d.get('Name',''),d.get('StartupWMClass','')):
                        if alias: result.setdefault(alias.casefold(),icon)
            except (OSError,ValueError,KeyError,configparser.Error): pass
    return result

MAX_IMPORT_BYTES = 32 * 1024 * 1024

def read_json(path):
    with Path(path).open('rb') as f:
        raw = f.read(MAX_IMPORT_BYTES + 1)
    if len(raw) > MAX_IMPORT_BYTES:
        raise ValueError('JSON exceeds 32 MiB limit')
    return json.loads(raw)

def validate_volume(d):
    if not isinstance(d,dict) or type(d.get('volume')) is not int or not 0<=d['volume']<=150 or type(d.get('mute')) is not bool:
        raise ValueError('Invalid volume (expected 0–150 percent)')

def validate_profile(p):
    if not isinstance(p,dict) or set(p)!={'apps','routes','sink','source'} or not isinstance(p['apps'],dict) or not isinstance(p['routes'],dict):
        raise ValueError('Invalid profile structure')
    for d in [*p['apps'].values(),p['sink'],p['source']]: validate_volume(d)
    if any(not isinstance(v,str) for v in p['routes'].values()) or any(not isinstance(p[k].get('name'),str) for k in ('sink','source')): raise ValueError('Invalid profile routing')

def validate_config(name, value):
    allowed={'settings.json':dict,'routes.json':dict,'hidden.json':list,'preferences.json':dict,'favorites.json':list,'aliases.json':dict,'routing-policy.json':dict,'profiles.json':dict}
    if name not in allowed or not isinstance(value,allowed[name]): raise ValueError('Invalid configuration: '+name)
    if name=='settings.json':
        for d in value.values(): validate_volume(d)
    elif name in ('routes.json','aliases.json'):
        if any(not isinstance(v,str) for v in value.values()): raise ValueError('Invalid mapping')
        if name=='aliases.json' and any(k==v or v in value for k,v in value.items()): raise ValueError('Invalid aliases')
    elif name in ('hidden.json','favorites.json'):
        if any(not isinstance(v,str) for v in value): raise ValueError('Invalid application list')
    elif name=='profiles.json':
        for k,p in value.items():
            if not k.strip(): raise ValueError('Empty profile name')
            validate_profile(p)
    elif name=='routing-policy.json':
        if value.get('mode','default') not in ('default','mute','alternative') or not isinstance(value.get('fallback',''),str): raise ValueError('Invalid routing policy')
    elif name=='preferences.json':
        for k in ('amplify','live_meters','microphone_monitoring','automatic_game_icons'):
            if k in value and type(value[k]) is not bool: raise ValueError('Invalid preference: '+k)
        if not isinstance(value.get('geometry',''),str): raise ValueError('Invalid geometry')
        appearance=value.get('appearance',{})
        if not isinstance(appearance,dict) or any(not isinstance(v,str) for v in appearance.values()): raise ValueError('Invalid appearance')
        for k,choices in {'theme':('Native','Dark','Light'),'density':('Comfortable','Compact'),'range':('-60','-48','-36'),'meter':('Segmented','Continuous')}.items():
            if k in appearance and appearance[k] not in choices: raise ValueError('Invalid appearance: '+k)
    return value

def load_config(path, default):
    try: return validate_config(path.name,read_json(path))
    except FileNotFoundError: return default
    except (OSError,ValueError,TypeError,RecursionError):
        logging.warning('Invalid configuration ignored: %s',path.name)
        return default

def validate_backup(data):
    if not isinstance(data,dict) or type(data.get('format')) is not int or data['format']!=1 or not isinstance(data.get('files'),dict) or not data['files']: raise ValueError('Invalid backup format')
    files=data['files']
    for k,v in files.items(): validate_config(k,v)
    icons={}; encoded=data.get('icons',{})
    if not isinstance(encoded,dict) or len(encoded)>512: raise ValueError('Invalid icon collection')
    total=0
    for k,v in encoded.items():
        if not re.fullmatch(r'[0-9a-f]{64}\.png',k) or not isinstance(v,str) or len(v)>6*1024*1024: raise ValueError('Invalid icon entry')
        raw=base64.b64decode(v,validate=True); total+=len(raw)
        if len(raw)>4*1024*1024 or total>16*1024*1024 or len(raw)<24 or not raw.startswith(b'\x89PNG\r\n\x1a\n') or raw[12:16]!=b'IHDR': raise ValueError('Invalid icon')
        w,h=int.from_bytes(raw[16:20],'big'),int.from_bytes(raw[20:24],'big')
        if not 0<w<=2048 or not 0<h<=2048: raise ValueError('Invalid icon dimensions')
        icons[k]=raw
    return files, icons

def pcm_peaks(raw, channels):
    usable=len(raw)//(2*channels)*(2*channels)
    samples=array.array('h'); samples.frombytes(raw[:usable])
    if sys.byteorder!='little': samples.byteswap()
    return [max((abs(x) for x in samples[i::channels]),default=0)/32768 for i in range(channels)],raw[usable:]

def meter_position(peak, floor=-60):
    db=20*math.log10(max(peak,0.000001))
    return max(0,min(100,(db-floor)/(-floor)*100))

class MeterBar(QWidget):

    def __init__(self):
        super().__init__()

        self.value = 0
        self.hold = 0
        self.until = 0
        self.floor = -60
        self.segmented = True

        self._cache_key = None
        self._dimmed = None
        self._bright = None
        self._edges = []
        self._previous_visual = None

        self.setMinimumHeight(16)

    def _visual_state(self):

        width = self.width()

        pos = meter_position(
            self.value,
            self.floor
        )

        hold = meter_position(
            self.hold,
            self.floor
        )

        return (
            width,
            self.height(),
            self.devicePixelRatioF(),
            self.floor,
            self.segmented,
            int(pos // 2),
            min(
                width - 2,
                round(hold * width / 100)
            ) if hold > 0 else None
        )

    def update_level(
        self,
        peak,
        floor,
        segmented,
        reset=False
    ):

        now = time.monotonic()

        self.floor = floor
        self.segmented = segmented
        self.value = peak

        if reset:
            self.hold = 0
            self.until = 0

        elif peak >= self.hold or now >= self.until:
            self.hold = peak
            self.until = now + 1.0

        state = self._visual_state()

        if state != self._previous_visual:
            self._previous_visual = state
            self.update()

    def _clear_render_cache(self):

        self._cache_key = None
        self._dimmed = None
        self._bright = None
        self._edges = []

    def _build_render_cache(self):

        width = self.width()
        height = self.height()
        dpr = self.devicePixelRatioF()

        key = (
            width,
            height,
            dpr,
            self.floor,
            self.segmented
        )

        if (
            key == self._cache_key
            and self._dimmed is not None
            and self._bright is not None
        ):
            return True

        self._clear_render_cache()

        physical_width = max(
            1,
            math.ceil(width * dpr)
        )

        physical_height = max(
            1,
            math.ceil(height * dpr)
        )

        # Bound per-meter cache allocations.
        if physical_width * physical_height > 262144:
            return False

        dimmed = QPixmap(
            physical_width,
            physical_height
        )

        bright = QPixmap(
            physical_width,
            physical_height
        )

        if dimmed.isNull() or bright.isNull():
            return False

        for pixmap in (dimmed, bright):
            pixmap.setDevicePixelRatio(dpr)
            pixmap.fill(QColor("#20262e"))

        edges = [0]

        dim = QPainter(dimmed)
        lit = QPainter(bright)

        try:

            for i in range(50):

                x = round(i * width / 50)
                end = round((i + 1) * width / 50)

                db = (
                    self.floor
                    + (i + 1) / 50 * (-self.floor)
                )

                color = QColor(
                    "#e65a55" if db >= -1
                    else "#e5ad42" if db >= -12
                    else "#45b982"
                )

                segment_width = max(
                    1,
                    end - x
                    - (1 if self.segmented else 0)
                )

                segment_height = max(
                    1,
                    height - 2
                )

                lit.fillRect(
                    x, 1,
                    segment_width,
                    segment_height,
                    color
                )

                color.setAlpha(55)

                dim.fillRect(
                    x, 1,
                    segment_width,
                    segment_height,
                    color
                )

                edges.append(end)

        finally:
            dim.end()
            lit.end()

        self._dimmed = dimmed
        self._bright = bright
        self._edges = edges
        self._cache_key = key

        return True

    def paintEvent(self, event):

        dpr = self.devicePixelRatioF()

        # Preserve the original rendering path for
        # narrow or fractional-scale widgets.
        if (
            self.width() < 50
            or self.height() < 3
            or abs(dpr - round(dpr)) > 0.000001
        ):
            self._clear_render_cache()
            return self._paint_original(event)

        if not self._build_render_cache():
            return self._paint_original(event)

        painter = QPainter(self)

        try:

            painter.drawPixmap(
                0, 0,
                self._dimmed
            )

            pos = meter_position(
                self.value,
                self.floor
            )

            segments = max(
                0,
                min(50, int(pos // 2))
            )

            if segments:

                painter.save()

                painter.setClipRect(
                    0,
                    0,
                    self._edges[segments],
                    self.height()
                )

                painter.drawPixmap(
                    0, 0,
                    self._bright
                )

                painter.restore()

            hold = meter_position(
                self.hold,
                self.floor
            )

            if hold > 0:

                painter.fillRect(
                    min(
                        self.width() - 2,
                        round(
                            hold * self.width() / 100
                        )
                    ),
                    0,
                    2,
                    self.height(),
                    QColor("#ffffff")
                )

        finally:
            painter.end()

    def _paint_original(self,event):
            painter=QPainter(self); width=self.width(); height=self.height(); pos=meter_position(self.value,self.floor); hold=meter_position(self.hold,self.floor)
            painter.fillRect(self.rect(),QColor('#20262e'))
            for i in range(50):
                x=round(i*width/50); end=round((i+1)*width/50); db=self.floor+(i+1)/50*(-self.floor)
                color=QColor('#e65a55' if db>=-1 else '#e5ad42' if db>=-12 else '#45b982')
                if (i+1)*2>pos: color.setAlpha(55)
                painter.fillRect(x,1,max(1,end-x-(1 if self.segmented else 0)),max(1,height-2),color)
            if hold>0:
                painter.fillRect(min(width-2,round(hold*width/100)),0,2,height,QColor('#ffffff'))
            painter.end()

class PeakMeter(QWidget):
    def __init__(self, channels=1):
        super().__init__(); self.channels=channels; self.bars=[]; self.floor=-60; self.segmented=True; self.label=QLabel('Monitoring off'); self.label.setWordWrap(True)
        layout=QVBoxLayout(self); layout.setContentsMargins(0,0,0,0); layout.setSpacing(2)
        for i in range(channels):
            bar=MeterBar(); layout.addWidget(bar); self.bars.append(bar)
        self.scale=QLabel('−60 dBFS                         −12     0'); layout.addWidget(self.scale); layout.addWidget(self.label)
    def update_peak(self, values, status=None):

        for bar, value in zip(self.bars, values):

            bar.update_level(
                value,
                self.floor,
                self.segmented,
                bool(status)
            )

        peak = max(values, default=0)

        scale = (
            f'{self.floor} to 0 dBFS'
            ' · amber −12 · red −1'
        )

        if self.scale.text() != scale:
            self.scale.setText(scale)

        if status:
            label = status

        elif peak >= 0.999:
            label = 'Peak at full scale'

        elif peak >= 0.001:

            db = 20 * math.log10(
                max(peak, 0.000001)
            )

            label = (
                f'Playing audio · {db:.1f} dBFS'
            )

        else:
            label = 'Silent'

        if self.label.text() != label:
            self.label.setText(label)

class PeakCapture:
    def __init__(self, parent, device, channels, stream=None):
        self.process=QProcess(parent); self.channels=channels; self.tail=b''; self.peak=[0.0]*channels; self.received=False; self.failed=False
        self.process.readyReadStandardOutput.connect(self.read); self.process.readyReadStandardError.connect(lambda:self.process.readAllStandardError()); self.process.errorOccurred.connect(self.error); self.process.finished.connect(self.error)
        args=['--raw','--format=s16le','--rate=8000','--channels='+str(channels),'--latency-msec=100','--client-name=StreamControl activity','--stream-name=StreamControl peak monitor','--device='+device]
        if stream is not None: args.append('--monitor-stream='+str(stream))
        self.process.start('parec',args)
    def error(self,*_): self.failed=True
    def read(self):
        values,self.tail=pcm_peaks(self.tail+bytes(self.process.readAllStandardOutput()),self.channels); self.received=True; self.peak=[max(a,b) for a,b in zip(self.peak,values)]
    def take(self):
        values=self.peak; self.peak=[0.0]*self.channels; return values
    def stop(self):
        self.process.blockSignals(True); self.process.kill(); stopped=self.process.waitForFinished(1000)
        if not stopped and self.process.state()!=QProcess.ProcessState.NotRunning: logging.error("Monitor process did not terminate: %s",self.process.processId())
        self.process.deleteLater()

from window_state import WindowState

class Mixer(QWidget):
    def __init__(self):
        super().__init__(); self.setWindowTitle(f'StreamControl v{VERSION}'); self.resize(620,760)
        self.overrides={}; self.seen={}; self.rows={}; self.known={}; self.active={}; self.master_drag=False; self.hidden=set(); self.hide_buttons={}; self.labels={}; self.icons={}; self.order=None
        self.hidden_path=CONFIG.with_name("hidden.json")
        self.local_paths_path=CONFIG.with_name('local-paths.json'); self.local_paths={}; self.location_pool=ThreadPoolExecutor(max_workers=1); self.location_jobs={}; self.location_attempted={}; self.location_pending={}; self.location_generation={}
        try:
            paths=json.loads(self.local_paths_path.read_text())
            if isinstance(paths,dict): self.local_paths={k:({'path':v,'source':'Previously remembered'} if isinstance(v,str) else v) for k,v in paths.items() if isinstance(v,str) or (isinstance(v,dict) and isinstance(v.get('path'),str))}
        except (OSError,ValueError): pass
        self.desktop_icons=desktop_icons(); self.favorites_path=CONFIG.with_name('favorites.json'); self.favorites=set(); self.collapsed=[False,False]
        try: self.favorites=set(load_config(self.favorites_path,[]))
        except (OSError,ValueError): pass
        self.profiles_path=CONFIG.with_name("profiles.json"); self.profiles={}
        try:
            self.profiles=load_config(self.profiles_path,{})
            for profile in self.profiles.values(): validate_profile(profile)
        except (OSError,ValueError,TypeError,AttributeError): self.profiles={}
        self.favorite_buttons={}; self.device_rows={}; self.icon_cache={}; self.custom_icons=CONFIG.with_name("icons")

        self.game_cache=CONFIG.with_name('automatic-icons'); self.game_pool=ThreadPoolExecutor(max_workers=1); self.game_jobs={}; self.game_results={}; self.game_attempted=set(); self.game_names={}; self.icon_sources={}; self.game_clear_pending=False
        self.game_timer=QTimer(self); self.game_timer.timeout.connect(self.poll_game_icons); self.game_timer.timeout.connect(self.poll_locations); self.game_timer.start(500)
        self.alias_path=CONFIG.with_name('aliases.json'); self.policy_path=CONFIG.with_name('routing-policy.json'); self.aliases={}; self.policy={}; self.privacy={}
        for path,attr in ((self.alias_path,'aliases'),(self.policy_path,'policy')):
            try:
                value=load_config(path,{})
                if isinstance(value,dict): setattr(self,attr,value)
            except (OSError,ValueError): pass
        self.route_path=CONFIG.with_name('routes.json'); self.routes={}; self.sinks=[]; self.sources=[]; self.default_sink=''; self.route_widgets={}; self.route_attempts={}; self.route_error=''
        try: self.routes=load_config(self.route_path,{})
        except (OSError,ValueError): pass
        try: self.hidden=set(load_config(self.hidden_path,[]))
        except (OSError,ValueError): pass
        try: self.overrides=load_config(CONFIG,{})
        except (OSError,ValueError): pass
        outer=QVBoxLayout(self); outer.setSpacing(10)
        brand=QHBoxLayout(); logo=QLabel(); logo.setPixmap(QIcon(str(Path(__file__).with_name('streamcontrol.svg'))).pixmap(36,36)); brand.addWidget(logo); brand.addWidget(QLabel('<b style="font-size:18pt">StreamControl</b><br>Personal audio management'),1); outer.addLayout(brand)
        self.tabs=QTabWidget(); outer.addWidget(self.tabs)
        mixer=QWidget(); layout=QVBoxLayout(mixer); self.tabs.addTab(mixer,'Mixer')
        devices=QWidget(); dl=QVBoxLayout(devices); self.tabs.addTab(devices,'Devices')
        settings=QWidget(); settings_scroll=QScrollArea(); settings_scroll.setWidgetResizable(True); settings_scroll.setWidget(settings); sl=QVBoxLayout(settings); self.tabs.addTab(settings_scroll,'Settings')
        for i,icon in enumerate(('audio-volume-high','audio-headphones','preferences-system')): self.tabs.setTabIcon(i,QIcon.fromTheme(icon))
        profiles=QWidget(); pl=QVBoxLayout(profiles); self.tabs.addTab(profiles,'Profiles'); self.tabs.setTabIcon(3,QIcon.fromTheme('view-list-details'))
        pl.addWidget(QLabel('Save your current audio settings as a named profile. Applying a profile changes audio immediately.'))
        self.profile_combo=QComboBox(); pl.addWidget(self.profile_combo); self.update_profiles()
        for title,fn in [('Save current audio as profile…',self.save_profile),('Apply selected profile',self.apply_selected_profile),('Delete selected profile',self.delete_profile),('Export selected profile…',self.export_profile),('Import profile…',self.import_profile)]:
            button=QPushButton(title); pl.addWidget(button); button.clicked.connect(fn)
        pl.addStretch()
        self.tabs.setStyleSheet('QTabBar::tab { padding: 9px 18px; }')
        output_group=QGroupBox('Default output'); ol=QVBoxLayout(output_group); layout.addWidget(output_group)
        mic_group=QGroupBox('Default microphone'); ml=QVBoxLayout(mic_group); dl.addWidget(mic_group)
        audio_group=QGroupBox('Audio behaviour'); al=QVBoxLayout(audio_group); sl.addWidget(audio_group)
        config_group=QGroupBox('Configuration'); cl=QVBoxLayout(config_group); sl.addWidget(config_group)
        diag_group=QGroupBox('Diagnostics'); gl=QVBoxLayout(diag_group); sl.addWidget(diag_group)
        self.status=QLabel(); layout.addWidget(self.status)
        self.master_label=QLabel('Default output'); ol.addWidget(self.master_label)
        self.master=VolumeSlider(Qt.Orientation.Horizontal); self.master.setRange(0,100); ol.addWidget(self.master)
        self.master.valueChanged.connect(lambda _:self.set_master())
        self.output=QComboBox(); ol.addWidget(self.output); self.output.activated.connect(lambda _:self.select_device('sink',self.output))
        self.input=QComboBox(); ml.addWidget(self.input); self.input.activated.connect(lambda _:self.select_device('source',self.input))
        self.mic=VolumeSlider(Qt.Orientation.Horizontal); self.mic.setRange(0,100); ml.addWidget(self.mic); self.mic.valueChanged.connect(lambda _:self.device_volume('source',self.input,self.mic))
        self.ceiling=100; self.prefs_path=CONFIG.with_name('preferences.json')
        try: self.ceiling=150 if load_config(self.prefs_path,{}).get('amplify') else 100
        except (OSError,ValueError): pass
        self.amplify=QCheckBox('Allow output amplification to 150%'); self.amplify.setChecked(self.ceiling==150); al.addWidget(self.amplify); self.amplify.clicked.connect(self.set_ceiling)
        with QSignalBlocker(self.master): self.master.setMaximum(self.ceiling)
        self.master_mute=QCheckBox('Mute output'); ol.addWidget(self.master_mute); self.master_mute.clicked.connect(lambda v:self.write_device('sink',self.output.currentData(),'mute',int(v)))
        self.policy_combo=QComboBox(); self.policy_combo.addItems(['Switch to default output','Mute while preferred output unavailable','Use alternative output']); al.addWidget(QLabel('Preferred output disconnection')); al.addWidget(self.policy_combo)
        self.policy_combo.setToolTip('Mute policies are best effort; reconnect does not automatically unmute.'); self.policy_combo.setCurrentIndex({'default':0,'mute':1,'alternative':2}.get(self.policy.get('mode'),0)); self.fallback_combo=QComboBox(); al.addWidget(self.fallback_combo)
        self.policy_combo.activated.connect(self.save_policy); self.fallback_combo.activated.connect(self.save_policy)
        icon_group=QGroupBox('Automatic application icons'); il=QVBoxLayout(icon_group); sl.addWidget(icon_group)
        self.game_enabled=QCheckBox('Enable automatic game icons'); il.addWidget(self.game_enabled)
        try: self.game_enabled.setChecked(load_config(self.prefs_path,{}).get('automatic_game_icons',True) is True)
        except (OSError,ValueError,AttributeError): self.game_enabled.setChecked(True)
        self.game_enabled.toggled.connect(self.toggle_game_icons)
        for title,fn in [('Clear automatic icon cache',self.clear_game_icons),('Rebuild automatic icon cache',self.rebuild_game_icons),('Icon cache information…',self.game_cache_info)]:
            button=QPushButton(title); il.addWidget(button); button.clicked.connect(fn)
        self.game_status=QLabel(''); il.addWidget(self.game_status)
        grouping=QPushButton('Manage application identities…'); cl.addWidget(grouping); grouping.clicked.connect(self.manage_aliases)
        self.diag=QPushButton('Audio diagnostics…'); gl.addWidget(self.diag); self.diag.clicked.connect(self.diagnostics)
        device_scroll=QScrollArea(); device_scroll.setWidgetResizable(True); device_body=QWidget(); device_layout=QVBoxLayout(device_body); device_layout.setAlignment(Qt.AlignmentFlag.AlignTop); device_scroll.setWidget(device_body); dl.addWidget(device_scroll,1)
        self.device_groups={}
        for kind,title in [('sink','Output devices'),('source','Input devices')]:
            group=QGroupBox(title); self.device_groups[kind]=QVBoxLayout(group); device_layout.addWidget(group)
        backup=QPushButton('Export configuration backup…'); cl.addWidget(backup); backup.clicked.connect(self.backup_config)
        restore=QPushButton('Restore configuration backup…'); cl.addWidget(restore); restore.clicked.connect(self.restore_config)
        cl.addWidget(QLabel('Restore requires restarting StreamControl.')); sl.addStretch()
        self.filter=QComboBox(); self.filter.addItems(['All applications','Active streams','Inactive streams','Hidden applications']); layout.addWidget(self.filter); self.filter.currentIndexChanged.connect(self.visibility)
        self.search=QLineEdit(); self.search.setPlaceholderText("Search applications…"); layout.addWidget(self.search); self.search.textChanged.connect(self.visibility)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); body=QWidget(); self.list=QVBoxLayout(body); self.list.setAlignment(Qt.AlignmentFlag.AlignTop); scroll.setWidget(body); layout.addWidget(scroll)
        self.active_header=QPushButton(); self.inactive_header=QPushButton(); self.active_header.clicked.connect(lambda:self.toggle_section(0)); self.inactive_header.clicked.connect(lambda:self.toggle_section(1))
        for header in (self.active_header,self.inactive_header): header.setStyleSheet("font-weight: bold; padding: 5px;"); self.list.addWidget(header)
        outer.addWidget(QLabel(f'v{VERSION} · Saved preferences restore when playback starts.'))
        self.device_timer=QTimer(self); self.device_timer.timeout.connect(self.refresh_levels); self.device_timer.start(5000)
        self.device_pending=QTimer(self); self.device_pending.setSingleShot(True); self.device_pending.timeout.connect(self.refresh_levels)
        self.timer=QTimer(self); self.timer.timeout.connect(lambda: self.refresh(False)); self.timer.start(5000)
        self.pending=QTimer(self); self.pending.setSingleShot(True); self.pending.timeout.connect(lambda: self.refresh(False))
        self.sub=QProcess(self); self.sub.readyReadStandardOutput.connect(self.events); self.sub.readyReadStandardError.connect(lambda: self.sub.readAllStandardError()); self.sub.finished.connect(lambda *_: QTimer.singleShot(3000,self.subscribe)); self.subscribe()
        self.refresh()
        self.captures={}; self.app_meters={}; self.meter_retry={}; self.master_meter=PeakMeter(2); ol.addWidget(self.master_meter); self.mic_meter=PeakMeter(); ml.addWidget(self.mic_meter); self.master_meter.hide(); self.mic_meter.hide()
        self.monitor_toggle=QCheckBox('Enable live audio meters (while visible)'); al.addWidget(self.monitor_toggle)
        self.mic_toggle=QCheckBox('Allow microphone activity monitoring'); al.addWidget(self.mic_toggle)
        self.monitor_toggle.setToolTip('Uses local temporary parec streams; no audio saved. Up to eight application streams.'); self.mic_toggle.setToolTip('Explicitly enables microphone capture for level measurement only.')
        try: monitoring=load_config(self.prefs_path,{})
        except (OSError,ValueError): monitoring={}
        if not isinstance(monitoring,dict): monitoring={}
        self.monitor_toggle.setChecked(monitoring.get("live_meters") is True)
        self.mic_toggle.setChecked(monitoring.get("microphone_monitoring") is True)
        self.monitor_timer=QTimer(self); self.monitor_timer.timeout.connect(self.monitor_tick); self.monitor_timer.start(200)
        self.monitor_toggle.toggled.connect(self.save_monitoring); self.mic_toggle.toggled.connect(self.save_monitoring)
        self.tabs.currentChanged.connect(lambda _:self.monitor_tick()); QApplication.instance().aboutToQuit.connect(self.stop_monitors)
        self.appearance_group=QGroupBox('Appearance'); appearance=QVBoxLayout(self.appearance_group); sl.insertWidget(0,self.appearance_group)
        try: self.appearance=load_config(self.prefs_path,{}).get('appearance',{})
        except (OSError,ValueError,AttributeError): self.appearance={}
        if not isinstance(self.appearance,dict): self.appearance={}
        self.native_palette=QPalette(QApplication.instance().palette())
        self.native_style=QApplication.instance().style().objectName()
        self.native_stylesheet=QApplication.instance().styleSheet()
        self.appearance_controls={}
        for key,title,choices in [('theme','Theme',['Native','Dark','Light']),('density','Application card density',['Comfortable','Compact']),('range','Meter range (dBFS)',['-60','-48','-36']),('meter','Meter style',['Segmented','Continuous'])]:
            appearance.addWidget(QLabel(title)); combo=QComboBox(); combo.addItems(choices); combo.setCurrentText(str(self.appearance.get(key,choices[0]))); appearance.addWidget(combo); self.appearance_controls[key]=combo; combo.currentTextChanged.connect(self.save_appearance)
        accent=QPushButton('Choose accent colour…'); appearance.addWidget(accent); accent.clicked.connect(self.choose_accent)
        reset=QPushButton('Reset accent to theme default'); appearance.addWidget(reset); reset.clicked.connect(self.reset_accent)
        self.apply_appearance()
        try:
            geometry=load_config(self.prefs_path,{}).get('geometry','')
            if geometry: self.restoreGeometry(QByteArray.fromBase64(geometry.encode('ascii')))
        except (OSError,ValueError,AttributeError,TypeError): pass
        QApplication.instance().aboutToQuit.connect(self.save_geometry)
    def write_preferences(self, **updates):
        try: data=load_config(self.prefs_path,{})
        except (OSError,ValueError): data={}
        if not isinstance(data,dict): data={}
        data.update(updates); atomic_json(self.prefs_path,data)
    def save_monitoring(self,*_):
        try:
            self.write_preferences(live_meters=self.monitor_toggle.isChecked(), microphone_monitoring=self.mic_toggle.isChecked())
        except Exception as e:
            logging.exception("Monitoring preferences save failed")
            QMessageBox.warning(self,"Preferences not saved",str(e))
        self.monitor_tick()
    def save_geometry(self):
        if getattr(self,'restoring_config',False): return
        try: self.write_preferences(geometry=bytes(self.saveGeometry().toBase64()).decode('ascii'))
        except Exception: logging.exception('Window geometry save failed')
    def save_appearance(self,*_):
        self.appearance.update({k:c.currentText() for k,c in self.appearance_controls.items()}); self.write_preferences(appearance=self.appearance); self.apply_appearance()
    def choose_accent(self):
        color=QColorDialog.getColor(QColor(self.appearance.get('accent','#5294d9')),self,'Accent colour')
        if color.isValid(): self.appearance['accent']=color.name(); self.save_appearance()
    def reset_accent(self):
        self.appearance.pop('accent',None); self.save_appearance()
    def apply_appearance(self):
        app=QApplication.instance(); theme=self.appearance_controls['theme'].currentText()
        wanted=self.native_style if theme=='Native' else 'Fusion'
        if app.style().objectName().casefold()!=wanted.casefold():
            replacement=QStyleFactory.create(wanted)
            if replacement is not None: app.setStyle(replacement)
        palette=QPalette(self.native_palette) if theme=='Native' else QPalette(app.style().standardPalette())
        if theme!='Native':
            dark=theme=='Dark'
            roles={'Window':('#252932','#f3f4f6'),'WindowText':('#e8edf4','#20242a'),'Base':('#1d222a','#ffffff'),'AlternateBase':('#303640','#e8ebef'),'Text':('#e8edf4','#20242a'),'Button':('#353c47','#e4e7eb'),'ButtonText':('#e8edf4','#20242a'),'Mid':('#454d59','#c3c9d1'),'Light':('#515967','#ffffff'),'Midlight':('#414955','#e8ebef'),'Dark':('#171b22','#aeb6c0'),'Shadow':('#11151b','#89929e'),'ToolTipBase':('#303640','#ffffff'),'ToolTipText':('#e8edf4','#20242a'),'PlaceholderText':('#aab4c2','#596575'),'Highlight':('#5294d9','#2865a5'),'HighlightedText':('#101820','#ffffff')}
            for role,colors in roles.items(): palette.setColor(getattr(QPalette.ColorRole,role),QColor(colors[0 if dark else 1]))
            for role in ('WindowText','Text','ButtonText','PlaceholderText'):
                palette.setColor(QPalette.ColorGroup.Disabled,getattr(QPalette.ColorRole,role),QColor('#929ba8' if dark else '#727b87'))
        accent=QColor(self.appearance.get('accent',''))
        if accent.isValid():
            palette.setColor(QPalette.ColorRole.Highlight,accent)
            luminance=sum(w*(v/12.92 if v<=0.04045 else ((v+0.055)/1.055)**2.4) for w,v in zip((.2126,.7152,.0722),(accent.redF(),accent.greenF(),accent.blueF())))
            palette.setColor(QPalette.ColorRole.HighlightedText,QColor('#000000' if luminance>0.179 else '#ffffff'))
        app.setPalette(palette)
        if theme=='Native': app.setStyleSheet(self.native_stylesheet)
        else:
            bg=palette.color(QPalette.ColorRole.Window).name(); fg=palette.color(QPalette.ColorRole.WindowText).name(); base=palette.color(QPalette.ColorRole.Base).name(); panel=palette.color(QPalette.ColorRole.Button).name(); border=palette.color(QPalette.ColorRole.Mid).name(); hi=palette.color(QPalette.ColorRole.Highlight).name(); selected=palette.color(QPalette.ColorRole.HighlightedText).name()
            # Local SVG chevrons avoid Fusion's bevelled native arrow button.
            arrow_path=(Path(__file__).resolve().parent / ('chevron-dark.svg' if dark else 'chevron-light.svg')).as_posix()
            app.setStyleSheet(f"""
                QWidget {{ color: {fg}; }}
                QGroupBox {{ border: 1px solid {border}; border-radius: 7px; margin-top: 10px; padding-top: 7px; }}
                QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; }}
                QFrame#applicationCard {{ background: {panel}; border: 1px solid {border}; border-radius: 7px; }}
                QPushButton, QToolButton, QComboBox, QLineEdit {{ background: {base}; border: 1px solid {border}; border-radius: 5px; padding: 5px; }}
                QPushButton:hover, QToolButton:hover, QComboBox:hover {{ border-color: {hi}; }}
                QPushButton:pressed, QToolButton:pressed {{ background: {border}; }}
                QComboBox {{ padding-right: 28px; }}
                QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: top right; width: 26px; border: none; background: transparent; }}
                QComboBox::down-arrow {{ image: url("{arrow_path}"); width: 12px; height: 12px; }}
                QComboBox QAbstractItemView, QMenu {{ background: {base}; color: {fg}; selection-background-color: {hi}; selection-color: {selected}; }}
                QMenu::item:selected {{ background: {hi}; color: {selected}; }}
                QTabWidget::pane {{ border: 1px solid {border}; border-radius: 5px; }}
                QTabBar::tab {{ background: {bg}; border: none; padding: 9px 18px; }}
                QTabBar::tab:selected {{ border-bottom: 3px solid {hi}; }}
                QSlider::groove:horizontal {{ height: 5px; background: {border}; border-radius: 2px; }}
                QSlider::sub-page:horizontal {{ background: {hi}; border-radius: 2px; }}
                QSlider::handle:horizontal {{ background: {hi}; width: 13px; margin: -4px 0; border-radius: 6px; }}
                QScrollBar:vertical {{ background: {bg}; width: 9px; margin: 0; }}
                QScrollBar::handle:vertical {{ background: {border}; min-height: 24px; border-radius: 4px; }}
                QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
                QWidget:disabled {{ color: {palette.color(QPalette.ColorGroup.Disabled,QPalette.ColorRole.WindowText).name()}; }}
            """)
        # Explicitly refresh existing children, including widgets with local font styles.
        for widget in app.allWidgets():
            widget.setPalette(QPalette())
            widget.update()
        self.setPalette(palette)
        for widget in self.findChildren(QWidget): widget.setPalette(palette)
        for k,row in self.rows.items():
            self.style_card(row[0]); self.update_icon(k)
        for meter in [self.master_meter,self.mic_meter,*self.app_meters.values()]: self.style_meter(meter)
    def style_card(self,w):
        compact=getattr(self,'appearance',{}).get('density')=='Compact'
        w.layout().setContentsMargins(*( (6,4,6,4) if compact else (10,8,10,8)))
        w.layout().setSpacing(2 if compact else 6)
        if hasattr(w,'details'):
            w.details.setVisible(not compact or w.expand.isChecked())
            w.expand.setVisible(compact)
            w.icon_label.setFixedSize(22 if compact else 32,22 if compact else 32)
        if hasattr(w,'peak_meter'): self.style_meter(w.peak_meter)
    def icon_size(self): return 22 if self.appearance.get('density')=='Compact' else 32
    def style_meter(self,meter):
        value=getattr(self,'appearance',{}).get('range','-60'); meter.floor=int(value) if value in ('-60','-48','-36') else -60; meter.segmented=getattr(self,'appearance',{}).get('meter')!='Continuous'
        palette=QApplication.instance().palette(); meter.setPalette(palette)
        for label in (meter.label,meter.scale):
            label.setPalette(palette); label.setStyleSheet('color: '+palette.color(QPalette.ColorRole.WindowText).name()+'; background: transparent;')
        compact=hasattr(meter,'application_card') and self.appearance.get('density')=='Compact'
        meter.scale.setVisible(not compact)
        meter.layout().setSpacing(0 if compact else 2)
        for bar in meter.bars:
            bar.setFixedHeight(8 if compact else 16); bar.update()

    def stop_monitors(self):
        for capture in self.captures.values(): capture.stop()
        self.captures.clear(); self.meter_retry.clear()
    def monitor_tick(self):
        if not hasattr(self, '_window_state'):
            self._window_state = WindowState(
                self.windowTitle()
            )
            QApplication.instance().aboutToQuit.connect(
                self._shutdown_window_state
            )

        enabled = self._window_state.permits(
            self.monitor_toggle.isChecked(),
            self.isVisible(),
            self.isMinimized()
        )
        if not enabled and not self.captures and not self.master_meter.isVisible() and not self.mic_meter.isVisible() and not any(m.isVisible() for m in self.app_meters.values()): return
        desired={}; targets={}; mixer=enabled and self.tabs.currentIndex()==0; devices=enabled and self.tabs.currentIndex()==1
        for k,row in self.rows.items():
            if k not in self.app_meters:
                if not mixer: continue
                meter=PeakMeter(); meter.application_card=True; row[0].peak_meter=meter; self.style_meter(meter); row[0].layout().addWidget(meter); self.app_meters[k]=meter
            self.app_meters[k].setVisible(mixer and k in self.active)
        self.master_meter.setVisible(mixer); self.mic_meter.setVisible(devices and self.mic_toggle.isChecked())
        sinks={str(d.get('index')):d for d in self.sinks}
        def monitor_name(d): return d.get('monitor_source_name') or d.get('name','')+'.monitor'
        if mixer:
            d=next((d for d in self.sinks if d['name']==self.default_sink),None)
            if d: desired[('master',monitor_name(d),2,None)]=self.master_meter
            count=0
            for k,group in self.active.items():
                if k not in self.rows or not self.rows[k][0].isVisible(): continue
                for stream in group:
                    d=sinks.get(str(stream.get('sink')))
                    if d and count<8 and stream.get('index') is not None:
                        desired[(k,monitor_name(d),1,stream['index'])]=self.app_meters[k]; count+=1
        if devices and self.mic_toggle.isChecked() and self.input.currentData(): desired[('mic',self.input.currentData(),1,None)]=self.mic_meter
        for key in list(self.captures):
            if key not in desired: self.captures.pop(key).stop()
        now=time.monotonic()
        for key in list(self.meter_retry):
            if key not in desired: self.meter_retry.pop(key,None)
        for key,meter in desired.items():
            if key in self.captures and self.captures[key].failed:
                self.captures.pop(key).stop(); self.meter_retry[key]=now+5
            if key not in self.captures:
                if now < self.meter_retry.get(key,0): targets[meter]=([0.0]*meter.channels,False,True); continue
                self.meter_retry.pop(key,None)
                if not shutil.which('parec'): targets[meter]=([0.0]*meter.channels,False,True); continue
                self.captures[key]=PeakCapture(self,key[1],key[2],key[3])
            capture=self.captures[key]; values=capture.take(); entry=targets.setdefault(meter,([0.0]*meter.channels,False,False))
            targets[meter]=([max(a,b) for a,b in zip(entry[0],values)],entry[1] or capture.received,entry[2] or capture.failed)
        for meter,(values,received,failed) in targets.items(): meter.update_peak(values,'Monitor unavailable (check parec / PipeWire)' if failed else 'Waiting for audio data' if not received else None)
        for meter in [self.master_meter,self.mic_meter,*self.app_meters.values()]:
            if meter not in targets and meter.isVisible(): meter.update_peak([0]*meter.channels,'Not monitored (stream limit or unavailable)' if enabled else 'Monitoring off')
    def update_profiles(self):
        self.profile_combo.clear(); self.profile_combo.addItems(sorted(self.profiles))
    def save_profile(self):
        name,ok=QInputDialog.getText(self,'Save profile','Profile name (e.g. Gaming, Work, Media, Night)')
        name=name.strip()
        if not ok or not name: return
        if name in self.profiles and QMessageBox.question(self,'Replace profile',name+' already exists. Replace?')!=QMessageBox.StandardButton.Yes: return
        try:
            apps={**self.overrides,**{k:live(v[0]) for k,v in self.active.items() if not self.privacy_needed(k)}}
            p={'apps':apps,'routes':dict(self.routes)}
            for kind in ('sink','source'):
                device=pactl('get-default-'+kind).strip(); p[kind]={'name':device,**device_state(kind,device)}
            validate_profile(p); atomic_json(self.profiles_path,{**self.profiles,name:p}); self.profiles[name]=p; self.update_profiles(); self.profile_combo.setCurrentText(name)
        except Exception as e: self.report_error('Save profile',e)
    def apply_selected_profile(self): self.apply_profile(self.profile_combo.currentText())
    def apply_profile(self,name):
        if name not in self.profiles: return
        if QMessageBox.question(self,'Apply profile','Apply '+name+'? Audio volumes, mute states and routing will change.')!=QMessageBox.StandardButton.Yes: return
        p=self.profiles[name]
        try:
            validate_profile(p)
            sinks=json.loads(pactl('-f','json','list','sinks')); sources=json.loads(pactl('-f','json','list','sources'))
            defaults={kind:pactl('get-default-'+kind).strip() for kind in ('sink','source')}
            steps=[]
            def command(forward,undo): steps.append((lambda:pactl(*forward),lambda:pactl(*undo)))
            for kind,devices in [('sink',sinks),('source',sources)]:
                d=p[kind]; target=d['name']
                if not any(x['name']==target and available(x) for x in devices): raise ValueError('Profile device unavailable: '+target)
                old=device_state(kind,target)
                command(('set-'+kind+'-volume',target,str(d['volume'])+'%'),('set-'+kind+'-volume',target,str(old['volume'])+'%'))
                command(('set-'+kind+'-mute',target,int(d['mute'])),('set-'+kind+'-mute',target,int(old['mute'])))
                command(('set-default-'+kind,target),('set-default-'+kind,defaults[kind]))
            overrides={**self.overrides,**p['apps']}; routes=dict(p['routes']); available_names={d['name'] for d in sinks if available(d)}; sink_names={str(d['index']):d['name'] for d in sinks}
            for stream in streams():
                k=self.canonical(key(stream)); idx=stream['index']; old=live(stream); preferred=routes.get(k); actual=sink_names.get(str(stream.get('sink')))
                privacy=False
                if preferred:
                    target=preferred if preferred in available_names else p['sink']['name']
                    if preferred!='@default' and preferred not in available_names:
                        fallback=self.policy.get('fallback'); mode=self.policy.get('mode')
                        if mode=='alternative' and fallback in available_names: target=fallback
                        else: privacy=mode in ('mute','alternative')
                    if privacy: command(('set-sink-input-mute',idx,1),('set-sink-input-mute',idx,int(old['mute'])))
                    if actual and target!=actual: command(('move-sink-input',idx,target),('move-sink-input',idx,actual))
                if k in overrides:
                    d=overrides[k]; command(('set-sink-input-volume',idx,str(d['volume'])+'%'),('set-sink-input-volume',idx,str(old['volume'])+'%'))
                    command(('set-sink-input-mute',idx,int(d['mute'] or privacy)),('set-sink-input-mute',idx,int(old['mute'])))
            changes={CONFIG:json.dumps(overrides,indent=2).encode(),self.route_path:json.dumps(routes,indent=2).encode()}
            steps.append((lambda:replace_files(changes,CONFIG.parent/('profile-rollback-'+str(time.time_ns()))),lambda:None))
            run_reversible(steps)
            self.overrides=overrides; self.routes=routes; self.route_attempts.clear(); self.refresh()
        except Exception as e: self.report_error('Apply profile failed',e)
    def delete_profile(self):
        name=self.profile_combo.currentText()
        if name and QMessageBox.question(self,'Delete profile','Delete '+name+'?')==QMessageBox.StandardButton.Yes:
            try:
                new=dict(self.profiles); del new[name]; atomic_json(self.profiles_path,new); self.profiles=new; self.update_profiles()
            except Exception as e: self.report_error('Delete profile',e)
    def export_profile(self):
        name=self.profile_combo.currentText()
        if not name: return
        path,_=QFileDialog.getSaveFileName(self,'Export profile','streamcontrol-profile.json','JSON (*.json)')
        if path:
            try: atomic_json(Path(path),{'format':1,'name':name,'profile':self.profiles[name]})
            except Exception as e: self.report_error('Export profile',e)
    def import_profile(self):
        path,_=QFileDialog.getOpenFileName(self,'Import profile','','JSON (*.json)')
        if not path: return
        try:
            d=read_json(Path(path)); name=d['name']; p=d['profile']; validate_profile(p)
            if d['format']!=1 or not isinstance(name,str) or not name.strip(): raise ValueError('Invalid profile file')
            if name in self.profiles and QMessageBox.question(self,'Replace profile',name+' already exists. Replace?')!=QMessageBox.StandardButton.Yes: return
            atomic_json(self.profiles_path,{**self.profiles,name:p}); self.profiles[name]=p; self.update_profiles()
        except Exception as e: self.report_error('Import profile',e)
    def report_error(self,title,e):
        logging.exception(title); QMessageBox.warning(self,title,str(e))
    def quick_volume(self,k):
        if k not in self.rows: return
        slider=self.rows[k][1]; v,ok=QInputDialog.getInt(self,self.name(k),'Volume (%)',slider.value(),0,slider.maximum())
        if ok: slider.setValue(v); self.change(k)
    def tray_menu(self,menu):
        menu.clear(); menu.addAction('Open mixer',self.show)
        menu.addAction('Master volume…',self.quick_master)
        apps=menu.addMenu('Active application volumes')
        for k in sorted(self.active,key=self.name): apps.addAction(self.name(k),lambda checked=False,k=k:self.quick_volume(k))
        profiles=menu.addMenu('Apply audio profile')
        for name in sorted(self.profiles): profiles.addAction(name,lambda checked=False,name=name:self.apply_profile(name))
        outputs=menu.addMenu('Select output device')
        for d in self.sinks:
            action=outputs.addAction(d.get('description',d['name']),lambda checked=False,name=d['name']:self.card_default('sink',name)); action.setEnabled(available(d))
        menu.addSeparator(); menu.addAction('Quit',QApplication.quit)
    def quick_master(self):
        v,ok=QInputDialog.getInt(self,'Master volume','Volume (%)',self.master.value(),0,self.master.maximum())
        if ok: self.master.setValue(v)
    def canonical(self,k):
        return self.aliases.get(k,k)
    def manage_aliases(self):
        from PySide6.QtWidgets import QDialog, QListWidget
        dialog=QDialog(self); dialog.setWindowTitle('Application identities'); lay=QVBoxLayout(dialog)
        lay.addWidget(QLabel('Select a primary identity and an identity to link. Primary settings take precedence.'))
        primary=QComboBox(); secondary=QComboBox(); lay.addWidget(primary); lay.addWidget(secondary)
        keys=sorted(set(self.known)|set(self.aliases)|set(self.aliases.values())|set(saved()))
        for k in keys:
            if k not in self.aliases: primary.addItem(k,k)
            secondary.addItem(k,k)
        links=QListWidget(); lay.addWidget(links)
        for k,v in sorted(self.aliases.items()): links.addItem(k+' → '+v)
        hint=QLabel(); lay.addWidget(hint)
        def suggest():
            k=primary.currentData(); matches=[x for x in keys if x!=k and identity_name(x)==identity_name(k or '')]
            hint.setText('Possible duplicates: '+(', '.join(matches) if matches else 'None'))
        primary.currentIndexChanged.connect(suggest); suggest()
        def commit(new):
            atomic_json(self.alias_path,new); self.aliases=new; dialog.accept(); self.rebuild_groups()
        def merge():
            a,b=primary.currentData(),secondary.currentData()
            if not a or not b or a==b or b in self.aliases.values(): return
            if QMessageBox.question(dialog,'Link identities','Use '+a+' settings for '+b+'? Original secondary preferences are retained for unlinking.')!=QMessageBox.StandardButton.Yes: return
            commit({**self.aliases,b:a})
        def unlink():
            item=links.currentItem()
            if item:
                k=item.text().split(' → ',1)[0]; new=dict(self.aliases); new.pop(k,None); commit(new)
        for title,fn in [('Link selected identities',merge),('Unlink selected mapping',unlink)]:
            button=QPushButton(title); lay.addWidget(button); button.clicked.connect(fn)
        dialog.resize(600,420); dialog.exec()
    def rebuild_groups(self):
        for row in self.rows.values(): row[0].hide(); row[0].deleteLater()
        for mapping in (self.rows,self.hide_buttons,self.favorite_buttons,self.route_widgets,self.icons,self.known): mapping.clear()
        self.order=None;
        if hasattr(self,"app_meters"): self.app_meters.clear(); self.stop_monitors()
        self.refresh()
    def save_policy(self,*_):
        self.policy={'mode':['default','mute','alternative'][self.policy_combo.currentIndex()],'fallback':self.fallback_combo.currentData() or ''}
        atomic_json(self.policy_path,self.policy); self.route_attempts.clear(); self.refresh()
    def persist(self):
        atomic_json(CONFIG,self.overrides)
    def set_master(self):
        try: pactl('set-sink-volume',self.output.currentData() or '@DEFAULT_SINK@',str(self.master.value())+'%')
        except Exception as e: self.status.setText(str(e))
    def apply(self,s,k):
        d=self.overrides[k]; i=s['index']; pactl('set-sink-input-volume',i,str(d['volume'])+'%'); pactl('set-sink-input-mute',i,int(d['mute'] or self.privacy_needed(k)))
    def change(self,k):
        _,slider,mute,_,_=self.rows[k]; self.overrides[k]={'volume':slider.value(),'mute':mute.isChecked()}
        try:
            self.persist()
            for s in self.active.get(k,[]): self.apply(s,k)
        except Exception as e: self.status.setText(str(e))
    def reset(self,k):
        self.overrides.pop(k,None); self.persist(); self.refresh()
    def subscribe(self):
        if self.sub.state()==QProcess.ProcessState.NotRunning:
            self._event_buffer = b""
            env = QProcessEnvironment.systemEnvironment()
            env.insert("LC_ALL", "C")
            self.sub.setProcessEnvironment(env)
            self.sub.start("pactl", ["subscribe"])
    def events(self):
        incoming = bytes(self.sub.readAllStandardOutput())
        data = getattr(self, "_event_buffer", b"") + incoming
        boundary = bytes([10])
        complete, separator, remainder = data.rpartition(boundary)

        if not separator:
            self._event_buffer = data if len(data) <= 65536 else b""
            return

        self._event_buffer = remainder if len(remainder) <= 65536 else b""

        refresh_apps = False
        refresh_devices = False

        for line in complete.splitlines():
            match = re.fullmatch(
                rb"Event '(new|change|remove)' on ([a-z-]+) #([0-9]+)",
                line.strip()
            )

            if not match:
                continue

            action, facility, index = match.groups()

            if facility == b"client":
                continue

            if facility == b"sink-input":
                refresh_apps = True

            elif facility in (b"server", b"card"):
                refresh_apps = True
                refresh_devices = True

            elif facility in (b"sink", b"source"):
                refresh_devices = True

                if action in (b"new", b"remove"):
                    refresh_apps = True

        if refresh_devices and not self.device_pending.isActive():
            self.device_pending.start(40)

        if refresh_apps and not self.pending.isActive():
            self.pending.start(80)
    def name(self,k):
        raw=k.split(':',1)[-1]
        if k in self.game_names: return self.game_names[k]
        return {'org.VideoLAN.VLC':'VLC','org.kde.elisa':'Elisa','org.freedesktop.libcanberra':'System sound (libcanberra)','kcm_soundtheme':'Sound theme settings','discord':'Discord','Notification':'System notifications'}.get(raw,raw)
    def hide_entry(self,k):
        if k in self.hidden: self.hidden.remove(k)
        else: self.hidden.add(k)
        self.hidden_path.parent.mkdir(parents=True,exist_ok=True)
        atomic_json(self.hidden_path,sorted(self.hidden))
        self.visibility()
    def toggle_section(self,i):
        self.collapsed[i]=not self.collapsed[i]; self.visibility()
    def favorite(self,k):
        if k in self.favorites: self.favorites.remove(k)
        else: self.favorites.add(k)
        atomic_json(self.favorites_path,sorted(self.favorites)); self.visibility()
    def refresh_icon_rows(self):
        self.icon_cache.clear(); self.icon_sources.clear()
        for k in self.rows:
            self.update_icon(k)
            self.rows[k][0].name_label.setText(self.name(k))
        if self.rows: self.visibility()
    def update_icon(self,k):
        self.icons[k].setPixmap(self.app_icon(k).pixmap(self.icon_size(),self.icon_size()))
        self.icons[k].setToolTip(self.icon_sources.get(k,'Generic fallback'))
    def toggle_game_icons(self,enabled):
        try: self.write_preferences(automatic_game_icons=enabled)
        except OSError as e:
            with QSignalBlocker(self.game_enabled): self.game_enabled.setChecked(not enabled)
            QMessageBox.warning(self,'Game icons',str(e)); return
        if not enabled:
            for f in self.game_jobs.values(): f.cancel()
            self.game_names.clear()
        else: self.game_attempted.clear()
        self.refresh_icon_rows()
    def clear_game_icons(self):
        if self.game_clear_pending: return
        # Persist disabled discovery so a clear survives restart until explicitly enabled.
        self.game_enabled.setChecked(False)
        if self.game_enabled.isChecked(): return
        self.game_clear_pending=True; self.game_enabled.setEnabled(False)
        self.game_status.setText('Waiting for discovery to stop…')
        for f in self.game_jobs.values(): f.cancel()
        self.poll_game_icons()
    def finish_game_clear(self):
        try:
            count,size=game_icons.cache_stats(self.game_cache)
            if self.game_cache.exists(): shutil.rmtree(self.game_cache)
            self.game_status.setText(f'Cleared {count} icons ({size:,} bytes). Discovery disabled until enabled or rebuilt.')
        except OSError as e:
            self.game_status.setText('Cache clear failed: '+str(e))
        finally:
            self.game_results.clear(); self.game_attempted.clear(); self.game_names.clear()
            self.game_clear_pending=False; self.game_enabled.setEnabled(True); self.refresh_icon_rows()
    def rebuild_game_icons(self):
        if self.game_clear_pending: return
        self.game_attempted.clear(); self.game_results.clear(); self.game_names.clear()
        self.game_enabled.setChecked(True)
        self.refresh_icon_rows(); self.game_status.setText('Discovery enabled; checking running applications.')
    def game_cache_info(self):
        count,size=game_icons.cache_stats(self.game_cache)
        sources={}
        for source in self.icon_sources.values(): sources[source]=sources.get(source,0)+1
        QMessageBox.information(self,'Icon cache',f'Cached image files: {count}\nTotal cache bytes: {size:,}\nPending jobs: {len(self.game_jobs)}\nDiscovery enabled: {self.game_enabled.isChecked()}\n\nDisplayed sources:\n'+'\n'.join(f'{k}: {v}' for k,v in sorted(sources.items())))
    def poll_game_icons(self):
        updated=False
        for k,f in list(self.game_jobs.items()):
            if not f.done(): continue
            del self.game_jobs[k]; updated=True
            if self.game_clear_pending or not self.game_enabled.isChecked(): continue
            try: name,path=f.result()
            except Exception: continue
            self.game_results[k]=path
            if name: self.game_names[k]=name
            if k in self.rows:
                self.icon_cache.pop(k,None); self.update_icon(k); self.rows[k][0].name_label.setText(self.name(k))
        if self.game_clear_pending and not self.game_jobs: self.finish_game_clear()
        elif self.rows and updated: self.visibility()
    def app_icon(self,k):
        import hashlib
        if k in self.icon_cache: return self.icon_cache[k]
        raw=k.split(':',1)[-1]; custom=self.custom_icons/(hashlib.sha256(k.encode()).hexdigest()+'.png')
        if custom.exists():
            icon=QIcon(str(custom))
            if not icon.isNull(): self.icon_sources[k]='Manually assigned'; self.icon_cache[k]=icon; return icon
        aliases=[raw,raw.removesuffix('.exe'),raw.lower().replace(' ','-')]
        for stream in self.active.get(k,[]):
            props=stream.get('properties',{}); aliases.extend(props.get(x,'') for x in ('application.icon_name','application.id','application.process.binary'))
        for alias in aliases:
            if not alias: continue
            for name in (self.desktop_icons.get(alias.casefold(),alias),alias):
                icon=QIcon(name) if os.path.isabs(name) else QIcon.fromTheme(name)
                if not icon.isNull(): self.icon_sources[k]='Native application / theme'; self.icon_cache[k]=icon; return icon
        if self.game_enabled.isChecked() and not self.game_clear_pending:
            if k not in self.game_results:
                name,path=game_icons.cached(k,self.game_cache); self.game_results[k]=path
                if name: self.game_names[k]=name
            path=self.game_results.get(k)
            if path:
                icon=QIcon(path)
                if not icon.isNull(): self.icon_sources[k]=game_icons.cache_source(k,self.game_cache); return icon
            if k in self.active and k not in self.game_attempted and k not in self.game_jobs and len(self.game_jobs)<16:
                props=dict(self.active[k][0].get('properties',{}))
                self.game_attempted.add(k); self.game_jobs[k]=self.game_pool.submit(game_icons.resolve,k,props,self.game_cache)
        self.icon_sources[k]='Generic fallback'; return QIcon.fromTheme('audio-x-generic')
    def valid_location(self,k):
        d=self.local_paths.get(k,{})
        p=Path(d.get('path',''))
        return p if p.is_absolute() and p.is_dir() else None
    def location_tooltip(self,k):
        if k in self.rows:
            p=self.valid_location(k)
            self.rows[k][0].name_label.setToolTip(k+'\n'+(str(p)+'\n'+self.local_paths[k].get('source','Remembered') if p else 'Application location not yet identified'))
    def store_location(self,k,path,source):
        self.local_paths[k]={'path':str(path),'source':source}
        try: atomic_json(self.local_paths_path,self.local_paths)
        except OSError as e: logging.warning('Could not save local path: %s',e)
        self.location_tooltip(k)
    def queue_location(self,k,action=None):
        if action: self.location_pending[k]=action
        if k in self.location_jobs: return
        props=[dict(x.get('properties',{})) for x in self.active.get(k,[])]
        signature=tuple((x.get('application.process.id'),x.get('application.process.binary')) for x in props)
        if not action and (not props or self.location_attempted.get(k)==signature or len(self.location_jobs)>=8): return
        self.location_attempted[k]=signature
        self.location_jobs[k]=(self.location_generation.get(k,0),self.location_pool.submit(game_icons.location_directory,k,props))
    def poll_locations(self):
        for k,(generation,future) in list(self.location_jobs.items()):
            if not future.done(): continue
            del self.location_jobs[k]
            if generation!=self.location_generation.get(k,0): continue
            try: result=future.result()
            except Exception as e: logging.warning('Location discovery failed: %s',e); result=None
            if result and not self.valid_location(k): self.store_location(k,*result)
            action=self.location_pending.pop(k,None)
            if action: self.location_action(k,action,False)
    def location_action(self,k,action,discover=True):
        p=self.valid_location(k)
        if not p:
            if discover: self.queue_location(k,action)
            else: QMessageBox.information(self,'Application location','No unambiguous application directory found. Use Set application location… or start playback and retry.')
            return
        if action=='copy': QApplication.clipboard().setText(str(p))
        elif not QDesktopServices.openUrl(QUrl.fromLocalFile(str(p))): QMessageBox.warning(self,'Browse local files','Unable to open '+str(p))
    def browse_local_files(self,k): self.location_action(k,'browse')
    def invalidate_location(self,k):
        self.location_generation[k]=self.location_generation.get(k,0)+1
        self.location_pending.pop(k,None); self.location_attempted.pop(k,None)
        job=self.location_jobs.pop(k,None)
        if job: job[1].cancel()
    def set_location(self,k):
        path=QFileDialog.getExistingDirectory(self,'Set application location',str(self.valid_location(k) or Path.home()))
        if path:
            self.invalidate_location(k); self.store_location(k,path,'Manually assigned')
    def reset_location(self,k):
        self.invalidate_location(k); self.local_paths.pop(k,None)
        try: atomic_json(self.local_paths_path,self.local_paths)
        except OSError as e: logging.warning('Could not save local path: %s',e)
        self.location_tooltip(k)
    def icon_menu(self,k,label,pos):
        import hashlib
        menu=QMenu(self); choose=menu.addAction('Choose local application icon…'); reset=menu.addAction('Reset custom icon'); menu.addSeparator(); browse=menu.addAction('Browse local files…'); copy=menu.addAction('Copy application path'); locate=menu.addAction('Set application location…'); forget=menu.addAction('Reset application location'); action=menu.exec(label.mapToGlobal(pos)); target=self.custom_icons/(hashlib.sha256(k.encode()).hexdigest()+'.png')
        if action==browse: self.browse_local_files(k); return
        if action==copy: self.location_action(k,'copy'); return
        if action==locate: self.set_location(k); return
        if action==forget: self.reset_location(k); return
        if action==choose:
            name,_=QFileDialog.getOpenFileName(self,'Choose icon','','Images (*.png *.jpg *.jpeg *.svg *.ico *.webp)')
            if not name: return
            pix=QIcon(name).pixmap(128,128)
            if pix.isNull(): QMessageBox.warning(self,'Icon','Unable to load image'); return
            self.custom_icons.mkdir(parents=True,exist_ok=True)
            if not pix.save(str(target),'PNG'): QMessageBox.warning(self,'Icon','Unable to save icon'); return
        elif action==reset: target.unlink(missing_ok=True)
        else: return
        self.icon_cache.pop(k,None); self.update_icon(k)
    def backup_config(self):
        name,_=QFileDialog.getSaveFileName(self,'Export backup','streamcontrol-backup.json','JSON (*.json)')
        if not name: return
        try:
            files={p.name:json.loads(p.read_text()) for p in (CONFIG,self.route_path,self.hidden_path,self.prefs_path,self.favorites_path,self.alias_path,self.policy_path,self.profiles_path) if p.exists()}
            data={'format':1,'files':files,'icons':{p.name:base64.b64encode(p.read_bytes()).decode() for p in self.custom_icons.glob('*.png') if re.fullmatch(r'[0-9a-f]{64}\.png',p.name)}}
            validate_backup(data); atomic_json(Path(name),data); validate_backup(read_json(Path(name))); QMessageBox.information(self,'Backup complete','Backup written and validated.')
        except Exception as e: self.report_error('Backup failed',e)
    def restore_config(self):
        name,_=QFileDialog.getOpenFileName(self,'Restore backup','','JSON (*.json)')
        if not name: return
        paused=False
        try:
            files,icons=validate_backup(read_json(Path(name)))
            if QMessageBox.question(self,'Restore backup','Replace included configuration files and exit StreamControl?')!=QMessageBox.StandardButton.Yes: return
            for t in (self.timer,self.pending,self.device_timer,self.device_pending): t.stop()
            self.sub.blockSignals(True); paused=True
            changes={CONFIG.with_name(k):json.dumps(v,indent=2).encode() for k,v in files.items()}
            changes.update({self.custom_icons/k:v for k,v in icons.items()})
            replace_files(changes,CONFIG.parent/('rollback-'+str(time.time_ns())))
            self.restoring_config=True
            self.restart_requested=QMessageBox.question(self,'Restore complete','Configuration restored. Restart StreamControl now?')==QMessageBox.StandardButton.Yes
            QApplication.quit()
        except Exception as e:
            logging.exception('Restore failed')
            if 'Rollback incomplete:' in str(e):
                self.restoring_config=True; QMessageBox.critical(self,'Rollback incomplete',str(e)); QApplication.quit(); return
            if paused: self.sub.blockSignals(False); self.timer.start(5000); self.device_timer.start(5000)
            QMessageBox.warning(self,'Restore failed',str(e))
    def visibility(self,*_):
        f=self.filter.currentIndex(); q=self.search.text().casefold()
        groups=[[],[]]
        for k,(w,*_) in self.rows.items():
            active=k in self.active
            button=self.hide_buttons[k]; hidden=k in self.hidden
            button.setIcon(visibility_icon(hidden,button.palette().buttonText().color()))
            tip="Restore application to mixer" if hidden else "Hide application from mixer (does not mute audio)"
            button.setToolTip(tip); button.setAccessibleName(tip)
            visible=(k in self.hidden if f==3 else k not in self.hidden and (f==0 or (f==1 and active) or (f==2 and not active))) and (q in self.name(k).casefold() or q in k.casefold())
            self.favorite_buttons[k].setText("★" if k in self.favorites else "☆"); w.setVisible(visible and not self.collapsed[0 if active else 1])
            if visible: groups[0 if active else 1].append(k)
        for group in groups: group.sort(key=lambda k:(k not in self.favorites,self.name(k).casefold(),k))
        order=tuple(tuple(g) for g in groups)
        if order!=self.order and not any(r[1].isSliderDown() for r in self.rows.values()):
            pos=0
            for header,group in zip((self.active_header,self.inactive_header),groups):
                self.list.removeWidget(header); self.list.insertWidget(pos,header); pos+=1
                for k in group:
                    w=self.rows[k][0]; self.list.removeWidget(w); self.list.insertWidget(pos,w); pos+=1
            self.order=order
        for header,group,name in zip((self.active_header,self.inactive_header),groups,('Active streams','Inactive applications')):
            header.setText(('▸ ' if self.collapsed[0 if header is self.active_header else 1] else '▾ ')+f'{name} ({len(group)})'); header.setVisible(bool(group))
    def refresh(self, refresh_device_state=True):
        try:
            if refresh_device_state or not getattr(self, '_device_snapshot_ready', False):
                if not self.refresh_devices(): return
            current=streams(); active={}; seen={}; restored=set(); changed=False
            attempts={}
            for stream in current:
                k=self.canonical(key(stream))
                if k in self.routes:
                    token=(stream['index'],k,stream.get('properties',{}).get('object.serial'))
                    target=self.route_target(k)
                    if self.privacy_needed(k) and not stream.get('mute'):
                        pactl('set-sink-input-mute',stream['index'],1); stream['mute']=True
                    actual=next((d['name'] for d in self.sinks if str(d['index'])==str(stream.get('sink'))),None)
                    signature=(target,actual)
                    if target and target!=actual and self.route_attempts.get(token)!=signature:
                        try: pactl('move-sink-input',stream['index'],target)
                        except Exception as e: self.route_error=str(e)
                    attempts[token]=signature if target==actual else None
            self.route_attempts=attempts
            for s in current:
                k=self.canonical(key(s))
                if not k: continue
                active.setdefault(k,[]).append(s); token=(s['index'],k,s.get('properties',{}).get('object.serial'))
                if token not in self.seen and k in self.overrides:
                    try:
                        self.apply(s,k); restored.add(k)
                    except subprocess.CalledProcessError: continue
                seen[token]=True
            self.seen=seen; self.active=active
            # Re-read after restoration so stale pre-write snapshots cannot replace preferences.
            if restored:
                current=streams(); active={}
                for stream in current:
                    k=self.canonical(key(stream))
                    if k: active.setdefault(k,[]).append(stream)
                self.active=active
            saved_state = saved()
            self.known.update({k:v for k,v in saved_state.items() if k not in self.aliases})
            for alias,primary in self.aliases.items():
                if primary not in self.known and alias in saved_state: self.known[primary]=saved_state[alias]
            for k, group in active.items():
                actual=live(group[0])
                self.known[k]=actual
                if k in self.overrides and not self.privacy_needed(k) and self.overrides[k]!=actual:
                    self.overrides[k]=actual; changed=True
            if changed: self.persist()
            self.known.update({k:v for k,v in self.overrides.items() if k not in self.aliases})
            for k,d in sorted(self.known.items()):
                if k not in self.rows:
                    w=QFrame(); w.setObjectName("applicationCard"); w.setFrameShape(QFrame.Shape.StyledPanel); l=QVBoxLayout(w); l.setContentsMargins(10,8,10,8); l.setSpacing(6); h=QHBoxLayout(); label=QLabel(self.name(k)); w.name_label=label; label.setStyleSheet("font-weight: 600;"); label.setToolTip(k); icon=QLabel(); icon.setPixmap(self.app_icon(k).pixmap(self.icon_size(),self.icon_size())); w.icon_label=icon; h.addWidget(icon); h.addWidget(label); h.addStretch(); fav=QToolButton(); fav.setToolTip("Pin to top of section"); fav.clicked.connect(lambda _,k=k:self.favorite(k)); self.favorite_buttons[k]=fav; h.addWidget(fav); status=QLabel(); h.addWidget(status); expand=QToolButton(); expand.setText("⋯"); expand.setCheckable(True); expand.setToolTip("Show routing, reset and hide controls"); w.expand=expand; h.addWidget(expand); l.addLayout(h)
                    h=QHBoxLayout(); slider=VolumeSlider(Qt.Orientation.Horizontal); slider.setRange(0,max(100,d['volume'])); h.addWidget(slider); mute=QCheckBox('Mute'); h.addWidget(mute); reset=QToolButton(); reset.setIcon(QIcon.fromTheme('edit-undo')); reset.setToolTip('Forget override'); more=QToolButton(); self.hide_buttons[k]=more; more.setAccessibleName('Hide application from mixer'); more.clicked.connect(lambda _,k=k:self.hide_entry(k)); l.addLayout(h); self.list.addWidget(w)
                    details=QWidget(); w.details=details; detail_layout=QHBoxLayout(details); detail_layout.setContentsMargins(0,0,0,0); route=QComboBox(); route.setToolTip('Persistent playback routing'); detail_layout.addWidget(route,1); detail_layout.addWidget(reset); detail_layout.addWidget(more); l.addWidget(details); expand.toggled.connect(lambda checked,w=w:self.style_card(w)); self.route_widgets[k]=route; route.activated.connect(lambda _,k=k:self.change_route(k));
                    label.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu); label.customContextMenuRequested.connect(lambda pos,k=k,label=label:self.icon_menu(k,label,pos)); self.icons[k]=icon; icon.setToolTip(self.icon_sources.get(k,'Generic fallback')); self.rows[k]=(w,slider,mute,status,reset); label.setText(self.name(k)); self.style_card(w); slider.committed.connect(lambda k=k:self.change(k)); slider.valueChanged.connect(lambda v,s=slider:s.setToolTip(f'{v}%')); mute.clicked.connect(lambda _,k=k:self.change(k)); reset.clicked.connect(lambda _,k=k:self.reset(k))
                w,slider,mute,status,reset=self.rows[k]; d=live(active[k][0]) if k in active else self.overrides.get(k,d)
                if not slider.isSliderDown(): slider.setMaximum(max(100,d['volume'])); slider.setValue(d['volume'])
                if k in active and k not in self.icon_cache: self.update_icon(k)
                self.location_tooltip(k)
                if k in active and not k.startswith('media.role:') and not self.valid_location(k): self.queue_location(k)
                self.fill_route(k)
                mute.setChecked(d['mute']); status.setText(f"{slider.value()}% · "+('Active' if k in active else 'Inactive')+(' · Override' if k in self.overrides else '')); reset.setEnabled(k in self.overrides)
            self.visibility(); self.status.setText('Routing error: '+self.route_error if self.route_error else 'Connected · PipeWire / Pulse compatibility')
        except Exception as e: self.status.setText('Audio connection / operation failed: '+str(e))
    def set_ceiling(self,checked):
        self.ceiling=150 if checked else 100
        self.prefs_path.parent.mkdir(parents=True,exist_ok=True)
        self.write_preferences(amplify=checked)
        self.refresh_devices()
    def write_device(self,kind,name,field,value):
        if not name: return
        try: pactl('set-'+kind+'-'+field,name,value)
        except Exception as e: self.status.setText(str(e))

    def refresh_devices(self):
        try:
            info = json.loads(pactl('-f', 'json', 'info'))
            sinks = json.loads(pactl('-f', 'json', 'list', 'sinks'))
            sources = [
                d for d in json.loads(
                    pactl('-f', 'json', 'list', 'sources')
                )
                if not d.get('name', '').endswith('.monitor')
            ]

            if not isinstance(info, dict):
                raise ValueError('Invalid server information')

            if not isinstance(sinks, list):
                raise ValueError('Invalid output device snapshot')

            if 'default_sink_name' not in info:
                raise ValueError('Default output field unavailable')

            if 'default_source_name' not in info:
                raise ValueError('Default input field unavailable')

            sink = info.get('default_sink_name') or ''
            source = info.get('default_source_name') or ''

            states = {}

            for kind, devices in (
                ('sink', sinks),
                ('source', sources)
            ):
                for d in devices:
                    values = [
                        int(v['value'])
                        for v in d.get('volume', {}).values()
                        if isinstance(v, dict) and 'value' in v
                    ]

                    if not values or not isinstance(d.get('mute'), bool):
                        raise ValueError(
                            'Invalid volume or mute data: '
                            + d.get('name', 'unknown')
                        )

                    states[(kind, d['name'])] = {
                        'volume': round(max(values) / 65536 * 100),
                        'mute': d['mute']
                    }

            old_sink = getattr(self, 'default_sink', None)
            old_source = getattr(self, '_snapshot_default_source', None)

            old_topology = getattr(self, '_snapshot_topology', None)

            topology = tuple(
                (
                    kind,
                    d['name'],
                    str(d.get('index')),
                    available(d)
                )
                for kind, devices in (
                    ('sink', sinks),
                    ('source', sources)
                )
                for d in devices
            )

            self.sinks = sinks
            self.sources = sources
            self.default_sink = sink
            self._snapshot_default_source = source
            self._snapshot_topology = topology
            self._device_snapshot_ready = True

            self.fill_devices(
                self.output, self.sinks, sink
            )

            self.fill_devices(
                self.input, self.sources, source
            )

            self.fill_devices(
                self.fallback_combo,
                self.sinks,
                self.policy.get('fallback', '')
            )

            for kind, devices, name, slider, limit in (
                ('sink', self.sinks, sink, self.master, self.ceiling),
                ('source', self.sources, source, self.mic, 100)
            ):
                if not name:
                    continue

                v = states.get((kind, name))

                if v is None:
                    continue

                if not slider.isSliderDown():
                    with QSignalBlocker(slider):
                        slider.setMaximum(max(limit, v['volume']))
                        slider.setValue(v['volume'])

                    slider.setToolTip(str(v['volume']) + '%')

                if kind == 'sink':
                    d = next(
                        (d for d in devices if d['name'] == name),
                        {}
                    )

                    self.master_label.setText(
                        d.get('description', name)
                        + ' · ' + str(v['volume']) + '%'
                    )

                    with QSignalBlocker(self.master_mute):
                        self.master_mute.setChecked(v['mute'])

            self.update_device_cards(source)

            topology_changed = (
                old_topology != topology
                or old_sink != sink
                or old_source != source
            )

            if topology_changed and old_topology is not None:
                pending = getattr(self, 'pending', None)

                if pending is not None and not pending.isActive():
                    pending.start(80)

            return True

        except Exception as e:
            self.status.setText(
                'Device refresh failed: ' + str(e)
            )
            return False

    def refresh_levels(self):
        return self.refresh_devices()
    def update_device_cards(self, source):
        present=set()
        for kind,devices,default in [('sink',self.sinks,self.default_sink),('source',self.sources,source)]:
            for d in devices:
                name=d['name']; k=(kind,name); present.add(k)
                if k not in self.device_rows:
                    card=QFrame(); card.setFrameShape(QFrame.Shape.StyledPanel); lay=QVBoxLayout(card); top=QHBoxLayout(); icon=QLabel(); icon.setPixmap(QIcon.fromTheme(d.get('properties',{}).get('device.icon_name','audio-input-microphone' if kind=='source' else 'audio-speakers')).pixmap(28,28)); top.addWidget(icon); label=QLabel(); label.setWordWrap(True); top.addWidget(label,1); default_btn=QPushButton('Set default'); top.addWidget(default_btn); lay.addLayout(top); info=QLabel(); lay.addWidget(info); row=QHBoxLayout(); slider=VolumeSlider(Qt.Orientation.Horizontal); row.addWidget(slider,1); percent=QLabel(); row.addWidget(percent); mute=QCheckBox('Mute'); row.addWidget(mute); lay.addLayout(row); self.device_groups[kind].addWidget(card)
                    slider.valueChanged.connect(lambda v,kind=kind,name=name,percent=percent:(percent.setText(f'{v}%'),self.write_device(kind,name,'volume',f'{v}%')))
                    mute.clicked.connect(lambda v,kind=kind,name=name:self.write_device(kind,name,'mute',int(v)))
                    default_btn.clicked.connect(lambda _,kind=kind,name=name:self.card_default(kind,name))
                    self.device_rows[k]=(card,label,info,slider,percent,mute,default_btn)
                card,label,info,slider,percent,mute,btn=self.device_rows[k]; ok=available(d); v=live(d); label.setText(d.get('description',name)); info.setText(('Hardware volume' if 'HW_VOLUME_CTRL' in d.get('flags',[]) else 'Software volume')+' · '+('Available' if ok else 'Unplugged')); btn.setText('Default' if name==default else 'Set default'); btn.setEnabled(ok and name!=default); slider.setEnabled(ok); mute.setEnabled(ok)
                if not slider.isSliderDown():
                    with QSignalBlocker(slider): slider.setRange(0,max(self.ceiling if kind=='sink' else 100,v['volume'])); slider.setValue(v['volume'])
                    percent.setText(f"{v['volume']}%")
                with QSignalBlocker(mute): mute.setChecked(v['mute'])
        for k in set(self.device_rows)-present:
            self.device_rows.pop(k)[0].deleteLater()
    def card_default(self,kind,name):
        try:
            pactl('set-default-'+kind,name); self.route_attempts.clear(); self.refresh()
        except Exception as e: self.status.setText(str(e))
    def diagnostics(self):
        from PySide6.QtWidgets import QDialog,QPlainTextEdit,QFileDialog
        dialog=QDialog(self); dialog.setWindowTitle('Audio diagnostics'); layout=QVBoxLayout(dialog)
        report=[]
        for cmd in [('wpctl','status'),('pactl','info'),('pactl','list','sinks'),('pactl','list','sources'),('pactl','list','cards')]:
            try: report.append('$ '+' '.join(cmd)+'\n'+subprocess.check_output(cmd,text=True,timeout=3,stderr=subprocess.STDOUT))
            except Exception as e: report.append(str(e))
        summary=[f'StreamControl v{VERSION}', 'Monitoring enabled: '+str(self.monitor_toggle.isChecked()), 'Microphone opt-in: '+str(self.mic_toggle.isChecked()), 'Capture processes: '+str([(str(k),c.process.processId()) for k,c in self.captures.items()]), 'Output mixer modes:']+[d.get('description',d['name'])+': '+('Hardware' if 'HW_VOLUME_CTRL' in d.get('flags',[]) else 'Software')+' / '+('available' if available(d) else 'unplugged') for d in self.sinks]
        content='\n'.join(summary)+'\n\n'+'\n'.join(report)
        view=QPlainTextEdit(content); view.setReadOnly(True); layout.addWidget(view)
        export=QPushButton('Export report…'); layout.addWidget(export)
        def save():
            name,_=QFileDialog.getSaveFileName(dialog,'Export diagnostics','streamcontrol-diagnostics.txt','Text (*.txt)')
            if name:
                try: Path(name).write_text(content)
                except OSError as e: QMessageBox.warning(dialog,'Export failed',str(e))
        export.clicked.connect(save); dialog.resize(720,500); dialog.exec()
    def fill_devices(self,combo,devices,selected):
        items=[(d.get('description',d['name'])+('' if available(d) else ' · Unplugged'),d['name']) for d in devices]
        if combo.view().isVisible(): return
        if [(combo.itemText(i),combo.itemData(i)) for i in range(combo.count())]!=items:
            combo.clear()
            for label,name in items: combo.addItem(label,name)
        for i,d in enumerate(devices): combo.model().item(i).setEnabled(available(d))
        combo.setCurrentIndex(combo.findData(selected))
    def select_device(self,kind,combo):
        try:
            if combo.currentData(): pactl('set-default-'+kind,combo.currentData())
            self.route_attempts.clear(); self.refresh()
        except Exception as e: self.status.setText(str(e))
    def device_volume(self,kind,combo,slider):
        try:
            if combo.currentData(): pactl('set-'+kind+'-volume',combo.currentData(),str(slider.value())+'%')
        except Exception as e: self.status.setText(str(e))
    def privacy_needed(self,k):
        preferred=self.routes.get(k)
        return bool(preferred and preferred!='@default' and not any(d['name']==preferred and available(d) for d in self.sinks) and (self.policy.get('mode')=='mute' or (self.policy.get('mode')=='alternative' and not any(d['name']==self.policy.get('fallback') and available(d) for d in self.sinks))))
    def route_target(self,k):
        preferred=self.routes.get(k)
        if preferred=='@default': return self.default_sink
        if any(d['name']==preferred and available(d) for d in self.sinks): return preferred
        if self.policy.get('mode')=='alternative':
            fallback=self.policy.get('fallback')
            if any(d['name']==fallback and available(d) for d in self.sinks): return fallback
        return self.default_sink
    def fill_route(self,k):
        combo=self.route_widgets[k]
        if combo.view().isVisible(): return
        preferred=self.routes.get(k,'')
        items=[('Automatic / system managed',''),('Always follow default','@default')]+[(d.get('description',d['name']),d['name']) for d in self.sinks if available(d)]
        if preferred and preferred not in [v for _,v in items]: items.append(('Unavailable: '+preferred,preferred))
        if [(combo.itemText(i),combo.itemData(i)) for i in range(combo.count())]!=items:
            combo.clear()
            for label,value in items: combo.addItem(label,value)
        combo.setCurrentIndex(combo.findData(preferred))
        actual={d['index']:d.get('description',d['name']) for d in self.sinks}
        combo.setToolTip('Current output: '+', '.join(sorted({actual.get(x.get('sink'),'Unknown') for x in self.active.get(k,[])})) if k in self.active else 'Saved routing preference')
    def change_route(self,k):
        value=self.route_widgets[k].currentData()
        if value: self.routes[k]=value
        else: self.routes.pop(k,None)
        try:
            atomic_json(self.route_path,self.routes)
            self.route_attempts.clear(); self.route_error=''; self.refresh()
        except Exception as e: self.status.setText(str(e))
    def device_dialog(self):
        from PySide6.QtWidgets import QDialog
        dialog=QDialog(self); dialog.setWindowTitle('Audio device volumes'); layout=QVBoxLayout(dialog)
        for kind,devices in [('sink',self.sinks),('source',self.sources)]:
            layout.addWidget(QLabel('Outputs' if kind=='sink' else 'Inputs'))
            for d in devices:
                layout.addWidget(QLabel(d.get('description',d['name'])))
                row=QHBoxLayout(); slider=VolumeSlider(Qt.Orientation.Horizontal); slider.setRange(0,max(self.ceiling if kind=='sink' else 100,live(d)['volume'])); slider.setValue(live(d)['volume']); row.addWidget(slider); mute=QCheckBox('Mute'); mute.setChecked(bool(d.get('mute'))); row.addWidget(mute); layout.addLayout(row)
                def change(command,name,value):
                    try: pactl(command,name,value)
                    except Exception as e: QMessageBox.warning(dialog,'Audio operation failed',str(e))
                slider.valueChanged.connect(lambda v,kind=kind,name=d['name']:change('set-'+kind+'-volume',name,str(v)+'%'))
                mute.clicked.connect(lambda checked,kind=kind,name=d['name']:change('set-'+kind+'-mute',name,int(checked)))
        dialog.resize(500,300); dialog.exec(); self.refresh()
    def hideEvent(self, event):
        if hasattr(self, '_window_state'):
            self._window_state.invalidate()
        if hasattr(self, 'captures'):
            self.stop_monitors()
        super().hideEvent(event)

    def showEvent(self, event):
        if hasattr(self, '_window_state'):
            self._window_state.invalidate()
        super().showEvent(event)

    def _shutdown_window_state(self):
        if hasattr(self, 'monitor_timer'):
            self.monitor_timer.stop()
        self.stop_monitors()
        if hasattr(self, '_window_state'):
            self._window_state.close()

    def closeEvent(self,event):
        if QSystemTrayIcon.isSystemTrayAvailable() and tray.isVisible(): self.hide(); event.ignore()
        else: event.accept(); QApplication.quit()

if __name__=='__main__':
    app=QApplication(sys.argv); app.setApplicationName('StreamControl'); app.setDesktopFileName('streamcontrol'); app.setWindowIcon(QIcon(str(Path(__file__).with_name('streamcontrol.svg')))); app.setQuitOnLastWindowClosed(False)
    CONFIG.parent.mkdir(parents=True,exist_ok=True)
    lock=QLockFile(str(CONFIG.with_name('instance.lock')))
    if not lock.tryLock(0):
        QMessageBox.warning(None,'StreamControl','StreamControl is already running. Quit the existing tray instance first.'); sys.exit(1)
    from logging.handlers import RotatingFileHandler
    logging.basicConfig(handlers=[RotatingFileHandler(CONFIG.with_name("streamcontrol.log"),maxBytes=1024*1024,backupCount=3)],level=logging.WARNING,format="%(asctime)s %(levelname)s %(message)s")
    window=Mixer(); tray=QSystemTrayIcon(app.windowIcon(),app); menu=QMenu(); menu.aboutToShow.connect(lambda:window.tray_menu(menu)); window.tray_menu(menu); tray.setContextMenu(menu); tray.activated.connect(lambda reason:window.show() if reason==QSystemTrayIcon.ActivationReason.Trigger else None); tray.show() if QSystemTrayIcon.isSystemTrayAvailable() else None; window.show(); code=app.exec(); window.sub.blockSignals(True); window.sub.kill(); window.sub.waitForFinished(1000); window.game_pool.shutdown(wait=True,cancel_futures=True); window.location_pool.shutdown(wait=True,cancel_futures=True);
    if window.game_clear_pending: window.finish_game_clear()
    lock.unlock();
    if getattr(window,"restart_requested",False): subprocess.Popen([sys.executable, str(Path(__file__).resolve())],start_new_session=True)
    sys.exit(code)
