Add-Type -AssemblyName System.Windows.Forms,System.Drawing
$b=[Windows.Forms.Screen]::PrimaryScreen.Bounds; $i=New-Object Drawing.Bitmap $b.Width,$b.Height
[Drawing.Graphics]::FromImage($i).CopyFromScreen(0,0,0,0,$b.Size); $m=New-Object IO.MemoryStream
$i.Save($m,[Drawing.Imaging.ImageFormat]::Png)
[Convert]::ToBase64String($m.ToArray()) -split '(.{1000})' | ?{$_} | %{"B64:$_"}
