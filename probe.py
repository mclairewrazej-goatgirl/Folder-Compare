import os,sys,time,tempfile,subprocess
sys.path.insert(0,os.getcwd());os.environ.setdefault('APPDATA','/tmp/w/none')
import folder_compare as f
out=sys.argv[1]; win=os.name=='nt'
t=tempfile.mkdtemp()
def mk(r,d,n,s=100):
    p=os.path.join(t,r,*d.split('/'));os.makedirs(p)
    for i in range(n):open(os.path.join(p,f"RCNX{i:04}.JPG"),"wb").write(b"x"*(s+i))
for r,n in(("Memory card",40),("Archive drive",28)):
    mk(r,"Unit 1/Site 01 North meadow",n);mk(r,"Unit 1/Site 02 Creek",15,900)
    for k in range(3,9):mk(r,f"Unit 2/Site {k:02}",12 if r[0]=='M' or k%2 else 7,1000*k)
mk("Memory card","Copy of Site 02 Creek",15,900)
if len(sys.argv)>2: os.symlink(t,os.path.join(t,"Memory card","Old link"))
f.load_settings=lambda:("","");f.save_settings=lambda*a:0
r,a=f.make_window()
def pump(s):
    e=time.time()+s
    while time.time()<e:r.update();time.sleep(.01)
def shot(n):
    pump(.6)
    if win:subprocess.run(["pwsh","-NoProfile","-File","shot.ps1",n])
    else:subprocess.run(['import','-window','root',f'{out}/{n}.png'])
r.attributes("-topmost",True)
if not win: shot('1start')
a.folder_a.set(os.path.join(t,"Memory card"));a.folder_b.set(os.path.join(t,"Archive drive"))
real=f.compare.scan_folder
if not win:
    def slow(folder,ext,prog,c):
        prog(334629);time.sleep(1.5);return real(folder,ext,prog,c)
    f.compare.scan_folder=slow
    a.start();shot('2run');f.compare.scan_folder=real
else:a.start()
while a.job:pump(.05)
pump(.3);tr=a.missing_b.folders.tree;tr.selection_set(tr.get_children()[0]);shot('3done')
if not win:
    a.copy();a.tabs.select(a.duplicates);shot('4dup')
