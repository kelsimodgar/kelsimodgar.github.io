# Draws the WebKit Auto Loader icon (version 2): a flat cyan WebKit globe with
# a white lightning bolt on a full dark blue square, and a cyan "V2" badge.
# No white corners, no gloss. Run from PowerShell:
#   powershell -ExecutionPolicy Bypass -File tools/make_icon.ps1
Add-Type -AssemblyName System.Drawing

$root = Split-Path -Parent $PSScriptRoot
$outDir = Join-Path $root 'pkg\sce_sys'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

function Draw-Icon([string]$dst, [int]$size) {
    $bmp = New-Object System.Drawing.Bitmap $size, $size, ([System.Drawing.Imaging.PixelFormat]::Format24bppRgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
    $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit

    # Flat full-bleed square background.
    $bg = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255, 13, 31, 58))
    $g.FillRectangle($bg, 0, 0, $size, $size)

    # Scale everything from a 512 design grid.
    $s = [float]($size / 512.0)
    function P([double]$x) { return [float]($x * $s) }

    $cyan = [System.Drawing.Color]::FromArgb(255, 34, 211, 238)
    $pen = New-Object System.Drawing.Pen $cyan, ([float](14 * $s))
    $pen.StartCap = [System.Drawing.Drawing2D.LineCap]::Round
    $pen.EndCap = [System.Drawing.Drawing2D.LineCap]::Round

    # Globe.
    $gx = P 226; $gy = P 226; $gr = P 138
    $g.DrawEllipse($pen, $gx - $gr, $gy - $gr, 2 * $gr, 2 * $gr)
    $g.DrawLine($pen, [float](P 88), $gy, [float](P 364), $gy)
    $g.DrawLine($pen, $gx, [float](P 88), $gx, [float](P 364))
    $g.DrawEllipse($pen, $gx - (P 62), $gy - $gr, 2 * (P 62), 2 * $gr)
    $g.DrawEllipse($pen, $gx - $gr, $gy - (P 62), 2 * $gr, 2 * (P 62))

    # Flat white lightning bolt.
    $pts = @(
        (New-Object System.Drawing.PointF ([float](P 262)), ([float](P 108))),
        (New-Object System.Drawing.PointF ([float](P 170)), ([float](P 246))),
        (New-Object System.Drawing.PointF ([float](P 222)), ([float](P 246))),
        (New-Object System.Drawing.PointF ([float](P 196)), ([float](P 356))),
        (New-Object System.Drawing.PointF ([float](P 300)), ([float](P 212))),
        (New-Object System.Drawing.PointF ([float](P 246)), ([float](P 212)))
    )
    $white = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255, 250, 252, 255))
    $g.FillPolygon($white, $pts)

    # Flat V2 badge.
    $bx = P 408; $by = P 408; $br = P 68
    $cyanBrush = New-Object System.Drawing.SolidBrush $cyan
    $g.FillEllipse($cyanBrush, $bx - $br, $by - $br, 2 * $br, 2 * $br)
    $cyanBrush.Dispose()
    $font = New-Object System.Drawing.Font('Segoe UI', [float](64 * $s), [System.Drawing.FontStyle]::Bold, [System.Drawing.GraphicsUnit]::Pixel)
    $dark = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255, 6, 18, 31))
    $sf = New-Object System.Drawing.StringFormat
    $sf.Alignment = [System.Drawing.StringAlignment]::Center
    $sf.LineAlignment = [System.Drawing.StringAlignment]::Center
    $rect = New-Object System.Drawing.RectangleF ([float]($bx - $br)), ([float]($by - $br - 2 * $s)), ([float](2 * $br)), ([float](2 * $br))
    $g.DrawString('V2', $font, $dark, $rect, $sf)

    $bmp.Save($dst, [System.Drawing.Imaging.ImageFormat]::Png)
    $font.Dispose(); $sf.Dispose(); $dark.Dispose(); $white.Dispose(); $pen.Dispose(); $bg.Dispose()
    $g.Dispose(); $bmp.Dispose()
    Write-Output "wrote $dst ${size}x${size}"
}

Draw-Icon (Join-Path $outDir 'icon0.png') 512
