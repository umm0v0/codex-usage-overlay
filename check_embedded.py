"""Exercise native badges without changing the active Codex conversation."""
import overlay as o

from embedded import Badge

o.u.SetProcessDPIAware()
root=o.root=o.hidden_root()
host=o.window(o.BG)
host.attributes('-alpha',0)
o.place(host,120,120,500,180)
root.update()
events=[]
w=Badge(host.hwnd,root,lambda x: events.append('hover'),
        lambda x,pinned:events.append('click'),lambda:None)
def check():
    assert o.u.IsChild(host.hwnd,w.hwnd)
    assert w.winfo_ismapped()
    assert o.u.GetWindowLongW(w.hwnd,-20)&0x80000
    w.process_input()
    if 'click' in events:
        w.withdraw()
        assert not w.winfo_ismapped()
        w.destroy()
        assert not o.u.IsWindow(w.hwnd)
        root.quit()
    else:
        root.after(15,check)
w.display((125,160,460,18),('Test',None,18))
o.u.PostMessageW(w.hwnd,512,0,0)
root.after(80,lambda:o.u.PostMessageW(w.hwnd,513,0,0))
root.after(15,check)
root.after(1200,root.quit)
root.mainloop()
assert events==['hover','click'] and not o.u.IsWindow(w.hwnd),events
root.destroy()
print('child window, hover, click and cleanup OK')
