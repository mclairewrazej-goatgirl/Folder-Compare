import os,sys,time,tempfile,subprocess
import folder_compare as f
t=tempfile.mkdtemp()
def mk(r,d,n,s=100):
    p=os.path.join(t,r,d);os.makedirs(p)
    for i in range(n):open(os.path.join(p,f"RCNX{i:04}.JPG"),"wb").write(b"x"*(s+i))
for r,n in(("Drive A",40),("Drive B",28)):
    mk(r,"Unit 1\\Site 1, north & co",n);mk(r,"Unit 1\\Site 2",15,900)
mk("Drive A","Copy of Site 2",15,900); mk("Drive A","Locked",3)
subprocess.run(["icacls",os.path.join(t,"Drive A","Locked"),"/inheritance:r","/deny","*S-1-1-0:(RD)"],stdout=subprocess.DEVNULL)
r,a=f.make_window();f.messagebox.showwarning=lambda *x,**k:print("WARN",x);f.messagebox.showerror=f.messagebox.showwarning
def pump(s):
    e=time.time()+s
    while time.time()<e:r.update();time.sleep(.01)
a.folder_a.set(t+"\\Drive A");a.folder_b.set(t+"\\Drive B");a.start()
while a.job:pump(.05)
pump(.5);tr=a.missing_b.folders.tree;tr.selection_set(tr.get_children()[0]);r.lift();r.attributes("-topmost",True);pump(1)
print("SAID",a.sentence.cget("text").replace("\n"," | "),a.result.skipped)
subprocess.run(["pwsh","-NoProfile","-File","shot.ps1"])
a.open_folder(os.path.join(t,"Drive A","Unit 1\\Site 1, north & co"));pump(6)
print(subprocess.run(["powershell","-NoProfile","-c","(New-Object -ComObject Shell.Application).Windows()|%{'EXPLORER '+$_.LocationURL}"],capture_output=True,text=True).stdout)
a.copy();a._close()
print("CLIP",subprocess.run(["powershell","-NoProfile","-c","(Get-Clipboard)[0..2] -join '|'"],capture_output=True,text=True).stdout)
print("SETTINGS",f.settings_file(),os.path.exists(f.settings_file()))
