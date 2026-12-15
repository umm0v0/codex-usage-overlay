import overlay as o
from overlay import *
o.data=dict(dashboard.snapshot(),thread_index=thread_index())
result=subprocess.check_output(['pwsh','-NoProfile','-File','anchors.ps1'],env={**os.environ,'USAGE_ONCE':'1'}).decode()
hwnd,nodes=json.loads(result)
print(hwnd,[r for r in nodes if r[0] in ('@input','更多操作','添加文件等内容',':你说：')])
s,pairs=match(nodes,o.data['sessions'])
print(s and s['id'],len(pairs))
assert s
u.SetProcessDPIAware()
o.root=hidden_root()
o.panel=window(CARD,popup=True);o.bounds=wt.RECT(0,0,1920,1080)
o.badges=[];o.active=[None,None];o.pinned=False;o.anchor=None
def wait(ms):
    done=tk.BooleanVar()
    o.root.after(ms,lambda:done.set(True))
    o.root.wait_variable(done)

def verify_window(w):
    hwnd=u.GetParent(w.winfo_id())
    style=u.GetWindowLongW(hwnd,-20)
    assert style & 0x80, 'WS_EX_TOOLWINDOW lost'
    assert style & 0x08000000, 'WS_EX_NOACTIVATE lost'
    assert not style & 0x40000, 'WS_EX_APPWINDOW set'
    assert u.GetForegroundWindow()!=hwnd, 'Overlay stole focus'

plus=['+',453,948,39,39]
for y in [882,744,515]:
    rect=footer_rect(['@input',458,y,980,938-y],plus,1020)
    assert rect==(718,1000,460,18)
assert footer_rect(['@input',458,882,980,56],plus,1008) is None
turn=next(x['turns'][-1] for x in o.data['sessions'] if x['turns'])
toolbar=[['复制',436,400,37,37],['朗读',513,400,37,37],['更多操作',590,400,37,37]]
assert action_row(toolbar,2)
assert not action_row(toolbar[1:],1)
toolbar[1][2]+=20
assert not action_row(toolbar,2)
test_pairs=[(['更多操作',590,400,37,37],turn)]
assert not settled(test_pairs)
wait(360)
assert settled(test_pairs)
test_pairs[0][0][2]+=45
assert not settled(test_pairs)
o.editor_top=862
badge(0,718,1000,'test',(s,None),BG,460,18)
o.root.update()
verify_window(o.badges[0])
enter(o.badges[0])
wait(65)
verify_window(o.panel)
wait(170)
assert o.panel.attributes('-alpha')==1
fixed=o.panel.rect
assert fixed[1]+fixed[3]<o.editor_top
for m in ['heat','recent','heat','stats']:
    show(m)
    wait(85)
    assert 0<abs(o.page.winfo_x())<PANEL_W
    wait(240)
    verify_window(o.panel)
    assert o.page.winfo_x()==0 and o.panel.rect==fixed
    assert len(o.panel.winfo_children())==1
    assert o.page.winfo_reqheight()<=PANEL_H
    print(m,o.panel.winfo_geometry())
close()
wait(150)
assert not o.panel.winfo_ismapped()
for _ in range(3):
    enter(o.badges[0])
    wait(200)
    verify_window(o.panel)
    close()
    wait(150)
    verify_window(o.panel)
print('Hover, fade and reopen window styles OK')
badge(1,633,480,'test',(s,turn),BG,156)
o.root.update()
o.root.winfo_pointerxy=lambda:(670,490)
schedule_hover(o.badges[1])
wait(70)
cancel_hover()
wait(160)
assert not o.anchor
schedule_hover(o.badges[1])
wait(240)
assert o.anchor==o.badges[1]
rect=o.panel.rect
enter(o.badges[0])
assert o.anchor==o.badges[1] and o.panel.rect==rect
o.stamp=9
scroll_started()
assert not u.IsWindowVisible(o.badges[1].hwnd)
assert not u.IsWindowVisible(o.panel.hwnd)
assert u.IsWindowVisible(o.badges[0].hwnd)
watch_motion()
wait(40)
assert not o.anchor and not o.badges[1].winfo_ismapped()
assert o.badges[0].winfo_ismapped()
assert not settled(test_pairs,9)
assert not settled(test_pairs,10)
wait(360)
assert not settled(test_pairs,10)
assert settled(test_pairs,11)
print('Hover lock, moving toolbar and fresh sample checks OK')
o.root.destroy()
