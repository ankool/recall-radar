# Walkthrough video

`site/media/walkthrough.mp4`: a 68-second captioned product walkthrough (1920x1080, 30 fps) recorded from the local site.
Real public NHTSA data; same caption and card style as Auto Claims Brief.

```
python3 -m http.server -d site 8765 &
node scripts/video/record.mjs http://localhost:8765/ /tmp/vid/frames             # all scenes
node scripts/video/record.mjs http://localhost:8765/ /tmp/vid/preview --preview   # one still per scene
node scripts/video/record.mjs http://localhost:8765/ /tmp/vid/frames --only=07-brief  # re-shoot one scene
```
Needs playwright-core or playwright and Chrome at /usr/bin/google-chrome. Each scene is encoded to its own segment with
`ffmpeg -framerate 30 -i <scene>/%05d.jpg -c:v libx264 -crf 18 -pix_fmt yuv420p`, then joined with `ffmpeg -f concat -c copy`,
so a changed scene is re-encoded alone.
