# Pen Plotter

I created a page that allows you to type in real handwriting and send it to my pen plotter, so it can write "stuff" for school.

Every letter and word is copied from real pages of handwriting, not from a font. Each time a letter comes up, a different copy of it is picked, turned and sized a little differently, so you can't find any similarities between it all.

## How to use it

1. Double-click `index.html`. It opens in your browser and needs nothing else running.
2. Type your text. The sheet shows exactly what the pen will draw.
3. Drag the box to move it, the square to resize it and the round handle to turn it. **Shuffle** picks different copies of the letters.
   To choose a copy yourself, highlight a letter or a word in the text and click the arrows. **Random** lets the page choose again.
4. Put the pen on the top-left corner of the paper and click **Print**. The job goes straight to the plotter and starts.

**Stop** cancels the job and lifts the pen. **Save G-code** saves the job as a file instead, to upload in Mainsail yourself.

The page has to be on the same network as the plotter. If the plotter's address changes, update it under **Plotter settings**.

The page remembers your boxes. To line text up with a form, open **Background and font** and choose the form's PDF. The PDF is only a guide and isn't plotted.

The online copy is at https://saleemmason.github.io/Pen-Plotter

## Add more handwriting

The tools need Python with `opencv-contrib-python`, `numpy` and `pillow`.

**Practice sheet (best):** print `handwriting/practice-sheet.pdf`, fill it in, put a photo of each page in `handwriting/photos/practice/`, then run:

```
python handwriting/tool/build.py
```

**Any other page:**

1. Save the photo as `handwriting/photos/sheet27.jpg` (the next free number) and add it to `handwriting/tool/sheets.json`.
2. Run `python handwriting/tool/segment.py sheet27`. It numbers every word and saves pictures of them in `handwriting/work/`.
3. Write what each number says in `handwriting/labels/sheet27.json`, for example `{"12": "water", "13": "~seperate"}`. The `~` means use the letters but not the whole word.
4. Run `python handwriting/tool/build.py`.

To check samples by eye, run `python handwriting/tool/view.py e r the`. To remove a bad one, add its id to `handwriting/labels/rejects.json` and build again.

## What's in here

| File | What it does |
|---|---|
| `index.html`, `style.css`, `js/page.js` | The page |
| `js/layout.js` | Picks the copies and lays out the lines |
| `js/choose.js` | Choosing copies yourself |
| `js/font.js` | Draws characters the handwriting doesn't have yet, from `Myfont-Regular.ttf` |
| `js/gcode.js` | Turns pen strokes into G-code |
| `js/plotter.js` | Sends the job to the plotter, and stops it |
| `handwriting/library.js` | The handwriting: pen strokes only, no pictures |
| `handwriting/tool/` | Builds the library from photos |

The photos and the notes on what they say (`handwriting/photos/`, `handwriting/labels/`) are never uploaded to GitHub. There is no other copy, so back them up.

## Tests

```
node js/test.js
python -m unittest discover handwriting/tool
```
