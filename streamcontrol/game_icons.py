# SPDX-License-Identifier: GPL-3.0-or-later
"""Local-only game discovery. No audio operations or network access."""
import os, re, json, hashlib, subprocess, shutil, tempfile
from pathlib import Path

def vdf(text):
    tokens=iter(re.findall(r'"(?:\\.|[^"\\])*"|[{}]',text))
    def parse(depth=0):
        if depth>16: raise ValueError('VDF nesting')
        result={}
        for key in tokens:
            if key=='}': return result
            if not key.startswith('"'): raise ValueError('VDF key')
            value=next(tokens)
            result[key[1:-1].replace('\\\\','\\')]=parse(depth+1) if value=='{' else value[1:-1].replace('\\\\','\\')
        return result
    return parse()

def read_vdf(path):
    try:
        with path.open() as f: return vdf(f.read(2_000_000))
    except (OSError,ValueError,StopIteration): return {}

def steam_roots(home):
    roots=[home/'.steam/steam',home/'.local/share/Steam',home/'.var/app/com.valvesoftware.Steam/.local/share/Steam']
    found=[]
    for root in roots:
        if not root.is_dir(): continue
        for p in [root]+[Path(x['path']) for x in read_vdf(root/'steamapps/libraryfolders.vdf').get('libraryfolders',{}).values() if isinstance(x,dict) and isinstance(x.get('path'),str)]:
            if p.is_absolute() and p.is_dir() and p.resolve() not in found: found.append(p.resolve())
    return found

def process_info(props):
    pid=str(props.get('application.process.id',''))
    if not pid.isdecimal() or int(pid)<=0: return {},[]
    proc=Path('/proc')/pid
    try:
        if proc.stat().st_uid!=os.getuid(): return {},[]
        with (proc/'environ').open('rb') as f: raw=f.read(262144)
        env=dict(x.decode(errors='replace').split('=',1) for x in raw.split(b'\0') if b'=' in x)
        with (proc/'cmdline').open('rb') as f: args=f.read(65536).decode(errors='replace').split('\0')
        return env,args
    except OSError: return {},[]

def discover(props, home=None):
    home=home or Path.home(); roots=steam_roots(home); env,args=process_info(props)
    ids=[props.get('steam.app.id'),props.get('application.steam.appid'),env.get('SteamAppId'),env.get('SteamGameId')]
    prefix=env.get('STEAM_COMPAT_DATA_PATH','')
    match=re.search(r'/compatdata/(\d+)(?:/|$)',prefix)
    if match: ids.append(match.group(1))
    appid=next((str(x) for x in ids if str(x).isdigit() and str(x)!='0'),None)
    name=None; candidates=[]
    if appid:
        for root in roots:
            manifest=read_vdf(root/'steamapps'/f'appmanifest_{appid}.acf').get('AppState',{})
            if isinstance(manifest,dict) and manifest.get('name'): name=manifest['name']
            cache=root/'appcache/librarycache'
            for pattern in (f'{appid}_icon.jpg',f'{appid}_icon.png',f'{appid}_logo.png',f'{appid}/icon.jpg',f'{appid}/icon.png'):
                p=cache/pattern
                if p.is_file(): candidates.append(p)
            for p in sorted((cache/appid).glob('*'))[:100]:
                if p.is_file() and re.fullmatch(r'[a-fA-F0-9]{40}\.(jpg|png)',p.name): candidates.append(p)
            for p in sorted((root/'userdata').glob(f'*/config/grid/{appid}_icon.*'))[:20]: candidates.append(p)
    exe=None
    bases=[]
    if env.get('WINEPREFIX'): bases.append(Path(env['WINEPREFIX']))
    if prefix: bases.append(Path(prefix)/'pfx')
    if appid: bases.extend(root/'steamapps/compatdata'/appid/'pfx' for root in roots)
    bases.append(home/'.wine')
    bottle=env.get('BOTTLE_NAME')
    if bottle and Path(bottle).name==bottle and bottle not in ('.','..'):
        bases.extend(home/p/bottle for p in ('.local/share/bottles/bottles','.var/app/com.usebottles.bottles/data/bottles/bottles'))
    for arg in args+[str(props.get('application.process.binary',''))]:
        arg=arg.strip('"')
        if not arg.lower().endswith('.exe'): continue
        options=[Path(arg)]
        if re.match(r'^[a-zA-Z]:[\\/]',arg):
            drive=arg[0].lower(); tail=arg[3:].replace('\\','/')
            options.extend(base/'dosdevices'/(drive+':')/tail for base in bases)
            if drive=='c': options.extend(base/'drive_c'/tail for base in bases)
            if drive=='z': options.append(Path('/')/tail)
        for p in options:
            if p.is_absolute() and p.is_file(): exe=p; break
        if exe: break
    return name,candidates,exe

def resolve(key, props, cache, home=None):
    """Worker-only: cache a local image or optional wrestool ICO extraction."""
    name,paths,exe=discover(props,home); cache.mkdir(parents=True,exist_ok=True)
    stem=hashlib.sha256(key.encode()).hexdigest(); meta=cache/(stem+'.json')
    for p in paths:
        try:
            if not 0<p.stat().st_size<=4*1024*1024: continue
            target=cache/(stem+p.suffix.lower()); data=p.read_bytes()
            if not (data.startswith(b'\x89PNG\r\n\x1a\n') or data.startswith(b'\xff\xd8') or data.startswith(b'\x00\x00\x01\x00')): continue
            target.write_bytes(data); meta.write_text(json.dumps({'name':name,'file':target.name,'source':'Steam library artwork'})); return name,str(target)
        except OSError: continue
    if exe and shutil.which('wrestool'):
        try:
            with tempfile.TemporaryDirectory() as d:
                subprocess.run(['wrestool','-x','-t','14','-o',d,str(exe)],timeout=5,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                for p in sorted(Path(d).glob('*.ico')):
                    if 0<p.stat().st_size<=4*1024*1024:
                        target=cache/(stem+'.ico'); target.write_bytes(p.read_bytes()); meta.write_text(json.dumps({'name':name,'file':target.name,'source':'Windows executable (wrestool)'})); return name,str(target)
        except (OSError,subprocess.SubprocessError): pass
    return cached(key,cache) if not name else (name,cached(key,cache)[1])

def cached(key,cache):
    stem=hashlib.sha256(key.encode()).hexdigest()
    try:
        d=json.loads((cache/(stem+'.json')).read_text()); f=d['file']
        if f not in [stem+s for s in ('.png','.jpg','.jpeg','.ico')]: return None,None
        p=cache/f
        if p.is_file(): return d.get('name'),str(p)
    except (OSError,ValueError,KeyError,TypeError): pass
    return None,None


def cache_source(key,cache):
    try:
        d=json.loads((cache/(hashlib.sha256(key.encode()).hexdigest()+'.json')).read_text())
        return d.get('source','Automatic cache (legacy; source unknown)')
    except (OSError,ValueError,AttributeError): return 'Automatic cache (source unknown)'

def cache_stats(cache):
    count=size=0
    for p in cache.glob('*'):
        try:
            if p.is_file() and not p.is_symlink():
                size+=p.stat().st_size
                count+=p.suffix.lower() in ('.png','.jpg','.jpeg','.ico')
        except OSError: continue
    return count,size


def local_directory(props, home=None):
    """Resolve an existing local directory; never launch the target executable."""
    home=home or Path.home()
    _,_,exe=discover(props,home)
    if exe: return exe.resolve().parent
    env,args=process_info(props)
    ids=[props.get('steam.app.id'),props.get('application.steam.appid'),env.get('SteamAppId'),env.get('SteamGameId')]
    match=re.search(r'/compatdata/(\d+)(?:/|$)',env.get('STEAM_COMPAT_DATA_PATH',''))
    if match: ids.append(match.group(1))
    for appid in (str(x) for x in ids if str(x).isdigit() and str(x)!='0'):
        for root in steam_roots(home):
            manifest=read_vdf(root/'steamapps'/f'appmanifest_{appid}.acf').get('AppState',{})
            folder=manifest.get('installdir','') if isinstance(manifest,dict) else ''
            if folder and Path(folder).name==folder and folder not in ('.','..'):
                path=root/'steamapps/common'/folder
                if path.is_dir(): return path.resolve()
    binary=str(props.get('application.process.binary',''))
    if binary.lower().endswith('.exe') or any(x.lower().endswith('.exe') for x in args): return None
    pid=str(props.get('application.process.id',''))
    if pid.isdecimal() and int(pid)>0:
        proc=Path('/proc')/pid
        try:
            if proc.stat().st_uid==os.getuid():
                path=(proc/'exe').resolve(strict=True)
                if path.is_file() and not re.match(r'^(wine|wineserver|proton|bwrap)',path.name,re.I): return path.parent
        except OSError: pass
    return None


def location_directory(key, props_list, home=None):
    """Conservative exact-name lookup, bounded to local registrations and processes."""
    import configparser, shlex, itertools
    home=home or Path.home()
    def norm(s):
        return re.sub(r'[^a-z0-9]', '', re.sub(r'\.exe$', '', str(s), flags=re.I).casefold())
    raw=key.split(':',1)[-1]
    if key.startswith('media.role:'): return None
    names={norm(raw)}
    for props in props_list:
        for field in ('application.name','application.id','application.process.binary'):
            if props.get(field): names.add(norm(Path(str(props[field])).name))
        p=local_directory(props,home)
        if p: return str(p),'Active audio stream'
    names.discard('')
    if not names: return None
    def unique(items):
        paths={str(p.resolve()) for p in items if p.is_dir()}
        return next(iter(paths)) if len(paths)==1 else None
    # Running processes: only same-user processes, exact executable or Windows argument.
    matches=[]
    for proc in itertools.islice(Path('/proc').iterdir(),8192):
        if not proc.name.isdecimal(): continue
        try:
            if proc.stat().st_uid!=os.getuid(): continue
            with (proc/'cmdline').open('rb') as f: args=f.read(65536).decode(errors='replace').split('\0')
            exe=(proc/'exe').resolve(strict=True)
            if not any(norm(a.replace('\\','/').rsplit('/',1)[-1]) in names for a in args[:12]) and norm(exe.name) not in names: continue
            p=local_directory({'application.process.id':proc.name},home)
            if p: matches.append(p)
        except (OSError,RuntimeError): continue
    p=unique(matches)
    if p: return p,'Running process'
    # Desktop entries: exact Name, desktop ID or executable basename; never execute Exec.
    matches=[]
    roots=[home/'.local/share/applications',home/'.local/share/flatpak/exports/share/applications',Path('/usr/share/applications'),Path('/usr/local/share/applications'),Path('/var/lib/flatpak/exports/share/applications')]
    for root in roots:
        for entry in itertools.islice(root.glob('*.desktop'),4096):
            try:
                cfg=configparser.ConfigParser(interpolation=None,strict=False); cfg.read(entry,encoding='utf-8'); d=cfg['Desktop Entry']; args=shlex.split(d.get('Exec',''))
                if not args: continue
                if not names.intersection({norm(d.get('Name','')),norm(entry.stem),norm(Path(args[0]).name)}): continue
                if d.get('Path') and Path(d['Path']).is_absolute() and Path(d['Path']).is_dir(): matches.append(Path(d['Path'])); continue
                if Path(args[0]).name in ('env','flatpak','wine','wine64','bottles','bottles-cli','sh','bash','steam'): continue
                exe=shutil.which(args[0]);
                if exe: matches.append(Path(exe).resolve().parent)
            except (OSError,ValueError,KeyError,configparser.Error): continue
    p=unique(matches)
    if p: return p,'Desktop registration'
    matches=[]
    for root in steam_roots(home):
        for manifest in itertools.islice((root/'steamapps').glob('appmanifest_*.acf'),4096):
            d=read_vdf(manifest).get('AppState',{})
            if not isinstance(d,dict): continue
            folder=d.get('installdir','')
            if folder and Path(folder).name==folder and folder not in ('.','..') and names.intersection({norm(d.get('name','')),norm(folder),norm(d.get('appid',''))}): matches.append(root/'steamapps/common'/folder)
    p=unique(matches)
    if p: return p,'Steam installation manifest'
    # Bounded conventional Windows installation folders, no recursive disk scan.
    prefixes=[home/'.wine']
    for root in (home/'.local/share/bottles/bottles',home/'.var/app/com.usebottles.bottles/data/bottles/bottles'):
        prefixes.extend(itertools.islice(root.glob('*'),128))
    matches=[]
    for prefix in prefixes:
        for base in (prefix/'drive_c/Program Files',prefix/'drive_c/Program Files (x86)',prefix/'drive_c'):
            for folder in itertools.islice(base.glob('*'),512):
                if not folder.is_dir(): continue
                if norm(folder.name) in names: matches.append(folder); continue
                for exe in itertools.islice(folder.glob('*.exe'),128):
                    if norm(exe.name) in names: matches.append(folder)
    p=unique(matches)
    return (p,'Wine / Bottles installation folder') if p else None
