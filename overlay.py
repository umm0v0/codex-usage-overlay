"""Read-only Windows companion for the Chinese Codex desktop UI."""
import ctypes as ct
from ctypes import wintypes as wt
import json, os, subprocess, threading, time, tkinter as tk
import sys
import sqlite3
import logging
from logging.handlers import RotatingFileHandler
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
import dashboard
from wheel import Wheel
from embedded import Badge

u = ct.windll.user32
BG, CARD, LIGHT, DIM = '#191919', '#292a2e', '#e4e5e8', '#b8bbc2'
GREEN = ['#3b3d41','#214c38','#24784a','#33ad62','#70db84']
data, frame, stamp = {}, [], 0
folder = Path(__file__).resolve().parent
PANEL_W, PANEL_H = 378, 364
page = mode_now = fade_job = slide_job = None
last_positions = None
stable_since = 0
editor_top = None
motion = threading.Event()
hover_job = None
last_sample = None
invalid_before = 0
wheel = None
target = int(os.environ.get('USAGE_HWND', '0'))
exit_code = 0
health_log=logging.getLogger('overlay')
last_composer=0
missing_since=None
last_reason=None
retry_after=0


def action_row(nodes, index):
    """Reject overflow buttons in file cards, menus and other toolbars."""
    _,x,y,width,height = nodes[index]
    if not 16 <= height <= 80 or not .7 <= width/height <= 1.4:
        return False
    buttons = {}
    for name,bx,by,bw,bh in nodes[max(0,index-6):index]:
        if abs(by+bh/2-y-height/2)<=3 and abs(bh-height)<=3:
            buttons[name]=bx
    return ('复制' in buttons and '朗读' in buttons
            and x-7*width < buttons['复制'] < buttons['朗读'] < x)


def compact(v):
    for base, unit in [(1e9,'B'),(1e6,'M'),(1e3,'K')]:
        if v >= base:
            return f'{v/base:.1f}{unit}'
    return str(v)


def question(t):
    return t['q'].split('## My request:')[-1].strip()


def normalize(text):
    return ' '.join(text.split())


def thread_index():
    # Local desktop metadata is optional. Never create or migrate Codex's DB.
    path=dashboard.ROOT/'state_5.sqlite'
    if not path.is_file():
        return {}
    index={}
    try:
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=.2)) as db:
            for sid,name,title,total in db.execute(
                    'SELECT id,name,title,tokens_used FROM threads WHERE archived=0'):
                key=normalize(name or title or '')
                if key:
                    index.setdefault(key,[]).append((sid,total))
    except sqlite3.Error:
        return {}
    return index


def match(nodes, sessions):
    title=next((normalize(r[1]) for r in nodes if r[0]=='@title'),'')
    indexed=data.get('thread_index',{}).get(title,[])
    identified=None
    if indexed:
        ids={sid for sid,_ in indexed}
        sessions=[s for s in sessions if s['id'] in ids]
        if len(indexed)==1:
            sid,total=indexed[0]
            if not sessions:
                return dict(id=sid,turns=[],indexed_tokens=total),[]
            identified=sessions[0]
        elif len(sessions)!=len(ids):
            return None,[]

    # Only attach a per-turn badge when the visible message identifies a turn.
    groups = []
    waiting = False
    for idx,row in enumerate(nodes):
        name = row[0].strip()
        if name == ':你说：':
            waiting = True
            groups.append(['',None])
        elif name.startswith(':ChatGPT 说'):
            waiting = False
        elif waiting and name.startswith(':') and len(name)>1:
            groups[-1][0] = normalize(name[1:])
            waiting = False
        elif name == '更多操作' and groups and action_row(nodes,idx):
            groups[-1][1] = row
    candidates = []
    for s in sessions:
        if s['sub']:
            continue
        ts = s['turns']
        for j,t in enumerate(ts):
            if not groups or not groups[-1][0] or not normalize(question(t)).startswith(groups[-1][0]):
                continue
            pairs = list(zip(reversed(groups),reversed(ts[:j+1])))
            valid = [(g[1],x) for g,x in pairs if g[0] and normalize(question(x)).startswith(g[0])]
            candidates.append((len(valid),s,valid))
    candidates.sort(key=lambda x:-x[0])
    if not candidates or len(candidates)>1 and candidates[0][0]==candidates[1][0]:
        return identified,[]
    return candidates[0][1:]


def display_session(nodes,sessions):
    s,pairs=match(nodes,sessions)
    if s is None and any(r[0].strip()==':你说：' for r in nodes):
        title=next((r[1] for r in nodes if r[0]=='@title'),'')
        s=dict(id='unmatched:'+title,unmatched=True,turns=[])
    return s,pairs


def quota(turns, idx):
    # Only use intervals within each turn and never subtract across a reset.
    value = 0
    count = 0
    partial = False
    for t in turns:
        prev = first = last = None
        for l in data['limits']:
            if l[0] < t['start']:
                prev = l
            elif l[0] <= t.get('end',data['now']):
                first = first or l
                last = l
            else:
                break
        if not last or not last[idx]:
            continue
        if not prev or t['start']-prev[0]>300 or not prev[idx] or prev[idx]['resets_at']!=last[idx]['resets_at']:
            prev = first
            partial = True
        if prev is last or not prev[idx] or not last[idx]['resets_at'] or prev[idx]['resets_at']!=last[idx]['resets_at']:
            continue
        d = last[idx]['used_percent']-prev[idx]['used_percent']
        if d>=0:
            count += 1
            value += d
    return ('+'+f'{value:g}'+('*' if partial or count<len(turns) else '')) if count else '—'


def metrics(ts):
    calls = [c for t in ts for c in t['calls']]
    inp,cache,out,reason,total = [sum(c[k] for c in calls) for k in range(1,6)]
    secs = sum(t['duration']/1000 if t.get('duration') else max(0,t.get('end',data['now'])-t['start']) for t in ts)
    speed = f'{out/secs:.1f}' if secs else '—'
    return inp,cache,out,reason,total,speed,len(calls)


def has_composer(nodes):
    names={row[0] for row in nodes if isinstance(row,list) and len(row)==5}
    return {'@input','添加文件等内容'} <= names


def reader(worker):
    global frame, stamp, last_composer
    for line in worker.stdout:
        if line.strip()=='moving':
            if worker is proc:
                motion.set()
            continue
        try:
            value=json.loads(line)
        except ValueError:
            continue
        if worker is not proc:
            return
        if not isinstance(value,list) or len(value)!=2 or not isinstance(value[1],list):
            continue
        frame=value
        stamp = time.monotonic()
        if has_composer(value[1]):
            last_composer=stamp


def reader_stalled(now,started,last,usable=None):
    # Allow PowerShell extra time for the first accessibility snapshot.
    if last<started:
        return now-started>8
    return now-last>3 or (usable is not None and now-max(started,usable)>5)


def start_reader():
    global proc,reader_started,frame,stamp,last_positions
    frame,stamp,last_positions=[],0,None
    reader_started=time.monotonic()
    shell=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    proc=subprocess.Popen([str(shell),'-NoProfile','-File',str(folder/'anchors.ps1')],
                          env={**os.environ,'USAGE_PARENT':str(os.getpid())},
                          stdout=subprocess.PIPE,encoding='utf8',errors='replace',
                          creationflags=subprocess.CREATE_NO_WINDOW)
    threading.Thread(target=reader,args=(proc,),daemon=True).start()


def ensure_reader():
    global retry_after
    if target and u.GetForegroundWindow()!=target:
        return
    now=time.monotonic()
    if proc.poll() is None:
        stale=reader_stalled(now,reader_started,stamp)
        if not stale and (now<retry_after or not reader_stalled(now,reader_started,stamp,last_composer)):
            return
        health_log.info('restart reader pid=%s cause=%s',proc.pid,'timeout' if stale else 'missing-composer')
        retry_after=now+30
        proc.terminate()
    elif time.monotonic()-reader_started<3:
        return
    start_reader()


def refresh():
    global data
    while True:
        data = dict(dashboard.snapshot(),thread_index=thread_index())
        time.sleep(4)


def hidden_root():
    previous = u.GetForegroundWindow()
    app = tk.Tk()
    app.withdraw()
    # Finish Tk's initial focus event before creating any toplevels.
    app.update_idletasks()
    if previous and u.GetForegroundWindow() == u.GetParent(app.winfo_id()):
        u.SetForegroundWindow(previous)
    return app


def window(bg, *, popup=False):
    w = tk.Toplevel(root,bg=bg)
    w.overrideredirect(True)
    # Tk rebuilds the HWND for -toolwindow and rewrites its extended style
    # on the first alpha change. Do both before setting WS_EX_NOACTIVATE.
    w.attributes('-toolwindow',True,'-topmost',True)
    w.withdraw()
    if popup:
        w.attributes('-alpha',0)
    w.update_idletasks()
    hwnd = u.GetParent(w.winfo_id())
    w.hwnd = hwnd
    u.SetWindowLongW(hwnd,-20,u.GetWindowLongW(hwnd,-20)|0x08000000)
    return w


def place(w,x,y,width,height):
    rect = (int(x),int(y),width,height)
    if getattr(w,'rect',None) != rect:
        # Never reposition a visible window. Tk otherwise paints the old
        # contents at the new coordinates for one compositor frame.
        if w.winfo_ismapped():
            w.withdraw()
        w.geometry(f'{width}x{height}+{int(x)}+{int(y)}')
        w.update_idletasks()
        w.rect = rect
    if not w.winfo_ismapped():
        w.deiconify()


def label(parent,text,fg=DIM,size=14,bold=False,**pack):
    l=tk.Label(parent,text=text,fg=fg,bg=parent['bg'],font=('Microsoft YaHei UI',-size,'bold' if bold else 'normal'),anchor='w',bd=0)
    l.pack(**pack)
    return l


def row(left,right,bold=False):
    f=tk.Frame(page,bg=CARD)
    f.pack(fill='x',padx=16,pady=3)
    label(f,right,LIGHT,14,bold,side='right')
    label(f,left,LIGHT if bold else DIM,14,bold,side='left')


def button(text,fn):
    b=tk.Button(page,text=text,command=fn,bg='#37393e',fg=LIGHT,activebackground='#484b51',activeforeground='white',bd=0,font=('Microsoft YaHei UI',-14),cursor='hand2')
    b.pack(fill='x',padx=14,pady=6,ipady=4)


def heat():
    today=datetime.now(dashboard.TZ).date()
    start=today-timedelta(days=16*7+today.weekday())
    days=[start+timedelta(days=i) for i in range((today-start).days+1)]
    vals=[data['days'].get(str(d),0) for d in days]
    row('今日   '+compact(vals[-1]),'近 7 天   '+compact(sum(vals[-7:]))+'    近 30 天   '+compact(sum(vals[-30:])))
    canvas=tk.Canvas(page,width=340,height=166,bg=CARD,highlightthickness=0)
    canvas.pack(pady=6)
    hint=label(page,'悬停查看每日用量   ·   全部本地会话',size=13)
    for i,(day,v) in enumerate(zip(days,vals)):
        x,y=i//7*20,i%7*20
        color=GREEN[min(4,1+int(3*(v/max(vals))**.5)) if v else 0]
        item=canvas.create_rectangle(x+2,y+2,x+18,y+18,fill=color,outline='')
        canvas.tag_bind(item,'<Enter>',lambda e,d=day,n=v:hint.config(text=f'{d}    {n:,} tok'))
        if day.day==1:
            canvas.create_text(min(319,x+15),153,text=f'{day.month}月',fill=DIM)
    button('最近会话 · Token 与额度消耗  →',lambda:show('recent'))


def fade(target, duration):
    global fade_job
    if fade_job:
        root.after_cancel(fade_job)
    start = time.monotonic()
    initial = float(panel.attributes('-alpha'))
    def step():
        global fade_job
        t = min(1,(time.monotonic()-start)/duration) if duration else 1
        panel.attributes('-alpha',initial+(target-initial)*t*t*(3-2*t))
        fade_job = root.after(15,step) if t<1 else None
        if t==1 and target==0:
            panel.withdraw()
    step()


def slide(old, direction):
    global slide_job
    if slide_job:
        root.after_cancel(slide_job)
        slide_job = None
    for child in panel.winfo_children():
        if child not in (page,old):
            child.destroy()
    start = time.monotonic()
    def step():
        global slide_job
        t = min(1,(time.monotonic()-start)/.21) if old else 1
        shift = direction*round(PANEL_W*(1-t*t*(3-2*t)))
        page.place(x=shift,y=0,width=PANEL_W,height=PANEL_H)
        if old:
            old.place_configure(x=shift-direction*PANEL_W)
        slide_job = root.after(15,step) if t<1 else None
        if t==1 and old:
            old.destroy()
    step()


def close(immediate=False):
    global pinned, anchor, mode_now
    pinned=False
    anchor=None
    mode_now=None
    fade(0,0 if immediate else .12)


def show(mode):
    global page,mode_now
    if not anchor:
        return
    order=['stats','heat','recent']
    old=page if mode_now and mode_now!=mode else None
    direction=-1 if old and order.index(mode)<order.index(mode_now) else 1
    mode_now=mode
    page=tk.Frame(panel,bg=CARD)
    s,t=anchor.payload
    ts=[t] if t else s['turns']
    title={'recent':'最近会话','heat':'近期用量','stats':'本轮用量' if t else '会话统计'}[mode]
    f=tk.Frame(page,bg=CARD)
    f.pack(fill='x',padx=16,pady=9)
    if mode=='heat':
        back=label(f,' ‹  ',size=18,side='left')
        back.config(cursor='hand2')
        back.bind('<Button-1>',lambda e:show('stats'))
    label(f,title,LIGHT,15,True,side='left')
    label(f,' × ',size=18,side='right').bind('<Button-1>',lambda e:close())
    tk.Frame(page,height=1,bg='#424348').pack(fill='x',padx=15,pady=3)
    if mode=='heat':
        heat()
    elif mode=='recent':
        row('最近活跃的主会话','Token     5h / 周 (pp)',True)
        for sess in [x for x in data['sessions'] if not x['sub']][:7]:
            turns=sess['turns']
            name=' '.join(question(turns[0]).split())[:11] or sess['project'][:10]
            row(name,f'{compact(metrics(turns)[4])}      {quota(turns,1)} / {quota(turns,2)}')
        button('‹  返回近期用量',lambda:show('heat'))
    elif s.get('unmatched'):
        row('无法唯一识别当前会话','')
        row('请给同名会话设置不同的标题，或等待日志更新。','')
        button('查看近期用量  →',lambda:show('heat'))
    elif not ts:
        total=s.get('indexed_tokens')
        row('会话累计（本地索引）',f'{total:,} tok' if total else '暂无数据',True)
        row('本地没有可用的逐轮明细','')
        row('无法计算缓存、速度和本轮额度变化','')
        button('查看近期用量  →',lambda:show('heat'))
    else:
        inp,cache,out,reason,total,speed,calls=metrics(ts)
        row(f'{len(ts)} 轮 · {calls} 次调用',f'{total:,} tok',True)
        row('缓存命中',f'{100*cache/max(inp,1):.1f}%')
        row('未缓存输入 / 缓存读取',f'{inp-cache:,} / {cache:,}')
        row('输出 / 其中推理',f'{out:,} / {reason:,}')
        first=[x['first'] for x in ts if x.get('first') is not None]
        row('首 Token 平均等待',f'{sum(first)/len(first)/1000:.2f} 秒' if first else '—')
        row('平均输出（含工具等待）',speed+' tok/s')
        row('额度变化 · 5h / 周',quota(ts,1)+' / '+quota(ts,2)+' pp')
        button('查看近期用量  →',lambda:show('heat'))
    if mode!='heat':
        label(page,'账户快照可能含并行任务 · * 部分区间 · — 无基线',size=12,pady=4)
    slide(old,direction)
    if not old:
        x,y,w,h=anchor.rect
        x=max(bounds.left+6,min(x+(w-PANEL_W)//2,bounds.right-PANEL_W-6))
        ceiling=bounds.top+60
        floor=editor_top if editor_top is not None else bounds.bottom
        top=min(floor,y)-PANEL_H-8
        if top<ceiling:
            top=min(y+h+6,floor-PANEL_H-8)
        if top<ceiling:
            close(True)
            return
        if not panel.winfo_ismapped():
            panel.attributes('-alpha',0)
        place(panel,x,top,PANEL_W,PANEL_H)
        panel.lift()
        fade(1,.16)


def enter(w,click=False):
    global anchor,pinned,away
    if not click and (pinned or anchor is not None):
        return
    if click and pinned and anchor==w:
        close()
        return
    away=0
    if anchor==w:
        pinned=click
        return
    active[:]=[w.payload[0]["id"],w.payload[1]["start"] if w.payload[1] else None]
    anchor=w
    pinned=click
    show('stats')


def cancel_hover():
    global hover_job
    if hover_job is not None:
        root.after_cancel(hover_job)
        hover_job=None


def schedule_hover(w):
    global hover_job
    cancel_hover()
    if anchor is not None:
        return
    rect=w.rect
    def open_if_still_here():
        global hover_job
        hover_job=None
        x,y=root.winfo_pointerxy()
        left,top,width,height=rect
        if (w.winfo_ismapped() and rect==w.rect and left<=x<left+width
                and top<=y<top+height and not motion.is_set()):
            enter(w)
    hover_job=root.after(180,open_if_still_here)


def pause_overlay():
    global exit_code
    exit_code=10
    root.destroy()


def badge(i,x,y,text,payload,bg,width,height=24):
    if i==len(badges) and target:
        try:
            badges.append(Badge(target,root,schedule_hover,enter,pause_overlay))
            health_log.info('native child attached')
        except OSError as exc:
            health_log.warning('child unavailable, use floating label: %s',exc)
    if i==len(badges):
        w=window(bg)
        l=label(w,'',size=14,fill='both',expand=True)
        l.config(cursor='hand2',anchor='center')
        l.bind('<Enter>',lambda e:schedule_hover(w))
        l.bind('<Leave>',lambda e:cancel_hover())
        l.bind('<MouseWheel>',lambda e:scroll_started())
        l.bind('<Button-1>',lambda e:enter(w,True))
        l.bind('<Button-3>',lambda e:pause_overlay())
        badges.append(w)
    w=badges[i]
    w.payload=payload
    style=(text,bg,height)
    if isinstance(w,Badge):
        w.display((int(x),int(y),width,height),style)
        return
    if getattr(w,'style',None)!=style:
        w.winfo_children()[0].config(text=text,bg=bg,pady=0,
            font=('Microsoft YaHei UI',-min(14,height-5)))
        w.style=style
    place(w,x,y,width,height)


def footer_rect(edit,plus,bottom):
    # The toolbar button ends inside the rounded composer. Reserve its padding.
    gap=bottom-int(plus[2]+plus[4])-round(plus[4]*.29)
    height=18
    if gap<height+2 or edit[3]<460:
        return None
    return int(edit[1]+edit[3]/2-230),bottom-height-2,460,height


def settled(pairs,sample=None):
    global last_positions,stable_since,last_sample
    if motion.is_set() or (sample is not None and sample<=invalid_before):
        return False
    positions=tuple((t['start'],*pos[1:]) for pos,t in pairs if pos)
    if positions!=last_positions:
        last_positions=positions
        stable_since=time.monotonic()
        last_sample=sample
    if sample is not None and sample==last_sample:
        return False
    return time.monotonic()-stable_since>=.32


def layout():
    global editor_top
    current=frame
    if not current or not data or time.monotonic()-stamp>2:
        return 0
    hwnd,nodes=current
    foreground=u.GetForegroundWindow()==hwnd
    if (not foreground and not target) or u.IsIconic(hwnd):
        return 0
    u.GetClientRect(hwnd,ct.byref(bounds))
    u.MapWindowPoints(hwnd,0,ct.byref(bounds),2)
    edit=next((r for r in nodes if r[0]=='@input'),None)
    plus=next((r for r in nodes if r[0]=='添加文件等内容'),None)
    if not edit or not plus:
        if (badges and isinstance(badges[0],Badge) and badges[0].payload[1] is None
                and time.monotonic()-last_composer<1 and badges[0].winfo_ismapped()):
            return 1
        return 0
    editor_top=int(edit[2]-plus[4]*.5)
    s,pairs=display_session(nodes,data['sessions'])
    if not s:
        return 0
    ts=s['turns']
    inp,cache,_,_,total,speed,_=metrics(ts)
    if ts:
        text=f'◴  {len(ts)} 轮  ·  {speed} tok/s      ◉  {compact(total)} tok  ·  缓存命中 {100*cache/max(inp,1):.1f}%'
    elif s.get('unmatched'):
        text='未识别当前会话  ·  查看近期用量'
    else:
        amount=s.get('indexed_tokens')
        text=(f'会话累计 {compact(amount)} tok' if amount else '会话累计暂不可用')+'  ·  暂无逐轮明细'
    if data['limits']:
        text+=f"      5h 已用 {data['limits'][-1][1]['used_percent']:g}%"
    i=0
    footer=footer_rect(edit,plus,bounds.bottom)
    if footer and (foreground or not badges or isinstance(badges[0],Badge)):
        x,y,width,height=footer
        badge(i,x,y,text,(s,None),BG,width,height)
        i+=1
    if not foreground or not settled(pairs,stamp) or time.monotonic()-stamp>1.5:
        return i
    for pos,t in pairs:
        if pos and bounds.top+115<pos[2]<edit[2]-70 and pos[1]+pos[3]+175<edit[1]+edit[3]:
            badge(i,pos[1]+pos[3]+6,pos[2]+pos[4]/2-12,'◉  用量 '+compact(metrics([t])[4])+' tok',(s,t),BG,156)
            i+=1
    return i


def scroll_started():
    # Runs on the UI thread inside the native message loop. Hide synchronously
    # without re-entering Tcl. watch_motion reconciles Tk's state afterwards.
    if motion.is_set():
        return
    motion.set()
    for w in badges:
        if w.payload[1] is not None and u.IsWindowVisible(w.hwnd):
            u.ShowWindow(w.hwnd,0)
    if anchor and anchor.payload[1] is not None:
        u.ShowWindow(panel.hwnd,0)


def watch_motion():
    global last_positions,invalid_before
    # Chromium may retain mouse capture while the pointer crosses a child.
    # Detect entry from the same screen rectangle used for the hover delay.
    pointer=wt.POINT()
    tracking=target and u.GetForegroundWindow()==target and u.GetCursorPos(ct.byref(pointer))
    for w in badges:
        if not isinstance(w,Badge):
            continue
        if w.rect:
            x,y,width,height=w.rect
            over=tracking and x<=pointer.x<x+width and y<=pointer.y<y+height and w.winfo_ismapped()
            if over and not w.inside and not w.pending:
                w.pending='hover'
            w.inside=bool(over)
        if w.pending:
            w.process_input()
    if motion.is_set():
        motion.clear()
        last_positions=None
        invalid_before=stamp
        cancel_hover()
        for w in badges:
            if w.payload[1] is not None:
                w.withdraw()
        if anchor and anchor.payload[1] is not None:
            close(True)
    root.after(8,watch_motion)


def check_visibility():
    global missing_since,last_reason,retry_after
    now=time.monotonic()
    current=frame
    if target and u.GetForegroundWindow()!=target:
        reason='background'
    elif not current or now-stamp>2:
        reason='no-fresh-snapshot'
    elif not has_composer(current[1]):
        reason='missing-composer'
    elif not data:
        reason='loading'
    elif any(w.payload[1] is None and u.IsWindowVisible(w.hwnd) for w in badges):
        reason='visible'
    else:
        reason='footer-hidden'
    if reason!=last_reason:
        health_log.info('footer=%s',reason)
        last_reason=reason
    if reason=='footer-hidden':
        missing_since=missing_since or now
        if now-missing_since>5 and now>=retry_after:
            health_log.info('refresh hidden footer and reader')
            retry_after=now+30
            for w in badges:
                w.withdraw()
            proc.terminate()
            start_reader()
    else:
        missing_since=None


def tick():
    if target and not u.IsWindowVisible(target):
        root.destroy()
        return
    try:
        update_overlay()
        check_visibility()
    except Exception as exc:
        health_log.warning('tick error type=%s',type(exc).__name__)
    root.after(110,tick)


def update_overlay():
    global away
    ensure_reader()
    if wheel:
        wheel.track(frame[0] if frame and frame[0]==u.GetForegroundWindow() else 0)
    count=layout()
    for w in badges[count:]:
        w.withdraw()
    if anchor:
        if ((target and u.GetForegroundWindow()!=target)
                or anchor not in badges[:count] or anchor.payload[0]['id']!=active[0]
                or (anchor.payload[1]['start'] if anchor.payload[1] else None)!=active[1]
                or panel.rect[1]+PANEL_H>editor_top):
            close(True)
        elif not pinned:
            x,y=root.winfo_pointerxy()
            px,py,pw,ph=panel.rect
            bridge=px<=x<px+pw and py+ph<=y<=anchor.rect[1]
            if any(w.winfo_rootx()<=x<w.winfo_rootx()+w.winfo_width() and w.winfo_rooty()<=y<w.winfo_rooty()+w.winfo_height() for w in (anchor,panel)):
                away=0
            else:
                away+=1
                if away>(9 if bridge else 3):
                    close()


if __name__=='__main__':
    u.SetProcessDPIAware()
    if not target:
        from follow_codex import find_window
        target=find_window()
        if target:
            os.environ['USAGE_HWND']=str(target)
    ct.windll.kernel32.CreateMutexW(None,False,'Local\\CodexUsageOverlay')
    if ct.windll.kernel32.GetLastError()==183:
        raise SystemExit
    handler=RotatingFileHandler(folder/'overlay.log',maxBytes=65536,backupCount=1)
    handler.setFormatter(logging.Formatter('%(asctime)s %(message)s'))
    health_log.addHandler(handler)
    health_log.setLevel(logging.INFO)
    root=hidden_root()
    bounds=wt.RECT()
    panel=window(CARD,popup=True)
    badges=[]
    pinned=False
    anchor=None
    active=[None,None]
    away=0
    wheel=Wheel(root,scroll_started)
    # The Codex-bundled pwsh is not on the normal Windows login PATH.
    start_reader()
    threading.Thread(target=refresh,daemon=True).start()
    try:
        watch_motion()
        tick()
        root.mainloop()
    finally:
        for w in badges:
            if isinstance(w,Badge):
                w.destroy()
        wheel.track(0)
        proc.terminate()
    sys.exit(exit_code)
