Add-Type -AssemblyName System.Drawing
$img = [System.Drawing.Image]::FromFile('C:\Users\chris\homelab-configs\vexrack-site\assets\vexrack-logo-square.jpg')
$sz = 512
$bmp = New-Object System.Drawing.Bitmap($sz, $sz)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.InterpolationMode = 'HighQualityBicubic'
$g.DrawImage($img, 0, 0, $sz, $sz)
$enc = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object { $_.MimeType -eq 'image/jpeg' }
$ep = New-Object System.Drawing.Imaging.EncoderParameters(1)
$ep.Param[0] = New-Object System.Drawing.Imaging.EncoderParameter([System.Drawing.Imaging.Encoder]::Quality, 80L)
$bmp.Save('C:\Users\chris\homelab-configs\vexrack-site\.deploy\logo512.jpg', $enc, $ep)
$g.Dispose(); $bmp.Dispose(); $img.Dispose()
(Get-Item 'C:\Users\chris\homelab-configs\vexrack-site\.deploy\logo512.jpg').Length
