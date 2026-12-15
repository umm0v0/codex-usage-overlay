"""A Win32 child control owned by this process, parented to the Codex client."""
import ctypes as c
from ctypes import wintypes as w
from wheel import controls, callback

u=c.windll.user32
g=c.windll.gdi32
u.CreateWindowExW.restype=w.HWND
u.BeginPaint.restype=w.HDC
u.BeginPaint.argtypes=[w.HWND,c.c_void_p]
u.EndPaint.argtypes=[w.HWND,c.c_void_p]
u.DrawTextW.argtypes=[w.HDC,w.LPCWSTR,c.c_int,c.POINTER(w.RECT),w.UINT]
g.CreateFontW.restype=w.HANDLE
g.SelectObject.restype=w.HANDLE
g.SelectObject.argtypes=[w.HDC,w.HANDLE]
g.DeleteObject.argtypes=[w.HANDLE]
g.SetTextColor.argtypes=[w.HDC,w.DWORD]
g.SetBkColor.argtypes=[w.HDC,w.DWORD]
g.ExtTextOutW.argtypes=[w.HDC,c.c_int,c.c_int,w.UINT,c.POINTER(w.RECT),w.LPCWSTR,w.UINT,c.c_void_p]


class Badge:
    def __init__(self,parent,root,on_hover,on_click,on_exit):
        self.parent=parent
        self.root=root
        self.hover=on_hover
        self.click=on_click
        self.exit=on_exit
        self.rect=None
        self.style=None
        self.inside=False
        self.pending=None
        self.font=None
        self.callback=callback(self.dispatch)
        # WS_CHILD | WS_CLIPSIBLINGS, no parent notifications or activation.
        # A layered child stays above Chromium's GPU-composited surface.
        self.hwnd=u.CreateWindowExW(0x08080004,'STATIC','',0x44000000,
                                    0,0,1,1,parent,0,0,0)
        if not self.hwnd:
            raise c.WinError()
        if not u.SetLayeredWindowAttributes(self.hwnd,0,255,2) or not controls.SetWindowSubclass(self.hwnd,self.callback,1,0):
            u.DestroyWindow(self.hwnd)
            raise OSError('Unable to initialize usage control')

    def dispatch(self,h,msg,wp,lp,ident,ref):
        if msg==15:  # WM_PAINT
            buf=c.create_string_buffer(128)
            dc=u.BeginPaint(h,buf)
            try:
                if self.style and dc:
                    r=w.RECT()
                    u.GetClientRect(h,c.byref(r))
                    old=g.SelectObject(dc,self.font)
                    g.SetBkColor(dc,0x191919)
                    g.SetTextColor(dc,0xc2bbb8)
                    g.ExtTextOutW(dc,0,0,2,c.byref(r),None,0,None)
                    u.DrawTextW(dc,self.style[0],-1,c.byref(r),0x825)
                    g.SelectObject(dc,old)
            finally:
                u.EndPaint(h,buf)
            return 0
        if msg==20: return 1
        if msg==132: return 1
        if msg==33: return 3
        if msg==512 and not self.inside:
            self.inside=True
            self.pending='hover'
        if msg==513:
            self.pending='click'
            return 0
        if msg==516:
            self.pending='exit'
            return 0
        return controls.DefSubclassProc(h,msg,wp,lp)

    def process_input(self):
        # Never re-enter Tcl from the native window procedure.
        action,self.pending=self.pending,None
        if action=='hover':
            self.hover(self)
        elif action=='click':
            self.click(self,True)
        elif action=='exit':
            self.root.after_idle(self.exit)

    def display(self,rect,style):
        x,y,width,height=rect
        origin=w.POINT(x,y)
        u.ScreenToClient(self.parent,c.byref(origin))
        if self.style!=style:
            if not self.font or self.style[2]!=height:
                if self.font:
                    g.DeleteObject(self.font)
                self.font=g.CreateFontW(-min(14,height-5),0,0,0,400,0,0,0,1,0,0,5,0,'Microsoft YaHei UI')
            self.style=style
            u.InvalidateRect(self.hwnd,None,False)
        if rect!=self.rect or not self.winfo_ismapped() or self.local!=(origin.x,origin.y):
            self.rect=rect
            self.local=(origin.x,origin.y)
            u.SetWindowPos(self.hwnd,0,origin.x,origin.y,width,height,0x50)
        if self.inside:
            p=w.POINT()
            u.GetCursorPos(c.byref(p))
            self.inside=x<=p.x<x+width and y<=p.y<y+height

    def withdraw(self):
        self.inside=False
        self.pending=None
        if u.IsWindowVisible(self.hwnd):
            u.ShowWindow(self.hwnd,0)

    def winfo_ismapped(self): return bool(u.IsWindowVisible(self.hwnd))
    def winfo_rootx(self): return self.rect[0]
    def winfo_rooty(self): return self.rect[1]
    def winfo_width(self): return self.rect[2]
    def winfo_height(self): return self.rect[3]

    def destroy(self):
        if u.IsWindow(self.hwnd):
            u.DestroyWindow(self.hwnd)
        if self.font:
            g.DeleteObject(self.font)
            self.font=None
