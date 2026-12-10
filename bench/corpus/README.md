# Portrait references

These four photographs are public-domain works according to their source file pages. The supplied 8-bit alpha masks are reference annotations. They are independent of PixMeld, U²-Net and rembg. The first three files were resized with Lanczos to fit within 512 × 512 pixels. The evaluation composites them against the same deterministic patterned background. The fourth retains its real background.

| Asset | Credit, source and annotation |
|---|---|
| daley.png | Office of the White House, transparent crop by César. [William M. Daley official portrait (transparent crop)](https://commons.wikimedia.org/wiki/File:William_M._Daley_official_portrait_(transparent_crop).png). Use the published alpha. |
| harris.png | United States Senate photographic studio. [Senator Harris official portrait](https://commons.wikimedia.org/wiki/File:Senator_Harris_official_portrait.png). Use the published alpha, including the fine hair boundary. |
| joplin.png | Historical photograph, transparent derivative credited to GuardianH. [Scott Joplin 1907 (transparent)](https://commons.wikimedia.org/wiki/File:Scott_Joplin_1907_(transparent).png). The alpha outlines the oval photographic mount. This case measures preservation of the inset as an object. |
| powell-scene.jpg and powell-mask.png | [Colin Powell (official portrait)](https://commons.wikimedia.org/wiki/File:Colin_powell_(official_portrait).png), public domain. The JPEG retains the original scene. PixMeld's manually traced binary silhouette covers the person including glasses and jacket and excludes the flag. This is a coarse outline, unsuitable for subpixel hair measurements. |

Other fixtures are generated from seed 42 in the benchmark or in the tests. Tests generate transparent logos, tiny images, a tagged sRGB profile, an EXIF-rotated photo, timed GIFs, and a multi-page PDF. The project license covers those generated fixtures and the Powell annotation.
