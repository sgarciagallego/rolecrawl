<!-- Diátaxis: how-to -->
[Guides](README.md) › [Make it yours](README.md#make-it-yours) · 5 minutes to read

# Your CV in your own look

![The same CV in three themes, side by side. Clear has the name at the left, over a blue line. Classic has the name at the left in a serif font, over a dark red line, and headings in small capitals between fine lines. Banner has the name in white on a dark green band across the top.](images/themes.png)

Choose a theme, your colour, your font, a logo and the paper, for your CV and your letters alike. Each is one line in your settings, and you can leave them all out.

<a id="before-you-begin"></a>

## Before you begin

- **`config.toml`, your settings,** is in `~/.config/rolecrawl/`, or `%APPDATA%\rolecrawl\` on Windows. [Open it](your-files.md#open-your-settings) in a text editor.
- **`Master CV.html`, your whole CV,** is in `Rolecrawl` in your vault. [Fill it in](evidence-and-master-cv.md#your-master-cv) first, or you see an invented person's CV here.

Each setting on this page is in `config.toml` already. Take the `#` from the start of its line, and change it.

If that CV has a `<style>` block that you wrote or changed, your own styles are used, and most of these settings do nothing. See [Your own CSS](your-own-css.md).

<details>
<summary>My master CV is from version 5.14.0 or older. What changes?</summary>

Nothing, until you set one of these. As long as you never changed the styles that came with it, it then prints in a theme.

</details>

<a id="see-how-it-looks"></a>

## See how it looks

```sh
rolecrawl preview
```

This prints your whole master CV and a sample letter, and opens both. It asks no AI, uses no network and changes nothing of yours. Until your master CV is filled in, you see an invented person's.

| To | Run |
|---|---|
| See your CV in every theme | `rolecrawl preview --all` |
| Try one theme without saving it | `rolecrawl preview --theme banner` |
| See each change as you save it | `rolecrawl preview --watch` |

`Warning:` marks what a draft would warn you about too. The lines after it say what you may not expect. Your master CV may take more pages here than a draft, which takes only a part of it.

In a container, run `docker compose run --rm rolecrawl preview`. The PDFs are then in `data/cache/rolecrawl/preview/`, beside `compose.yaml`.

### When a change shows

A setting counts from the next draft. One that you have already keeps its look and its images, so leave the old image files where they are.

<a id="pick-a-theme"></a>

## Pick a theme

1. Compare them on your own CV with `rolecrawl preview --all`.
2. Set the one you like:

   ```toml
   theme = "classic"
   ```

3. If the text feels small or crowded, change its size or its spacing:

   ```toml
   text_size = 11
   spacing = "roomy"
   ```

The themes are `clear`, `classic` and `banner`. All text starts at the left, in one column with real headings, so that people and an employer's program can read it. Four such programs gave back every word of all three, in the right order.

A CV has two pages at most, and a letter one, unless you change `cv_pages` or `letter_pages` in `config.toml`. A document that runs a few lines over its pages is [set a little tighter](checks.md#when-a-document-runs-over).

<a id="set-your-colour"></a>

## Set your colour

Give it as `#` and six digits, as colour pickers show it:

```toml
accent = "#1F5673"
```

It is used for headings and lines, and for the band in `banner`, whose words are white or black, whichever can be read. If yours is too pale for text, the headings get it darker, and `preview` tells you so.

<a id="use-your-font"></a>

## Use your font

Public Sans and Newsreader come with rolecrawl, and either works with any theme. To use another:

1. Download it. [Google Fonts](https://fonts.google.com) has many that are free, in a zip file.
2. Put its regular, bold and italic files in a folder called `fonts` beside your master CV. A zip may have them under `static`.
3. Name the font as its maker writes it:

   ```toml
   heading_font = "Lora"
   body_font = "Lora"
   ```

- **Keep the name of a `.woff2` file,** such as `Lora-Bold.woff2`, as rolecrawl knows it by that.
- **A font that is installed on your computer** works by its name alone. Another computer prints a different one, and the draft warns you.
- **Some licences forbid a font in a document.** A draft warns you when the file says so. For a `.woff2`, look at the licence yourself.

<a id="add-a-logo-or-a-photo"></a>

## Add a logo or a photo

1. Put the image in the folder of your master CV, as an SVG, PNG, JPEG or WebP file.
2. Name it:

   ```toml
   logo = "logo.svg"
   photo = "me.jpg"
   ```

**Think twice about a photo** in Canada, where the [Job Bank](https://www.jobbank.gc.ca/findajob/resources/write-good-resume) advises against one. In the United States, [employers are told not to ask](https://www.eeoc.gov/prohibited-employment-policiespractices). A draft warns you if your `country` is either.

A phone writes into a photo where it was taken, which may be your home. rolecrawl leaves that out of your PDFs.

<a id="change-the-paper"></a>

## Change the paper

You get US Letter when your `country` is the United States or Canada, and A4 anywhere else. To choose it yourself, set this to `letter` or `A4`:

```toml
paper = "letter"
```

<a id="choose-what-stands-above-a-letter"></a>

## Choose what stands above a letter

A letter has the date and the company's name above its greeting. To leave one out, or to add the job's title, list what you want. `[]` leaves out all of them:

```toml
letter_parts = ["date", "company", "subject"]
```

The date is the day of the draft. A check warns you once it is three days old, so that you can change it in the HTML.

<a id="the-line-under-your-name"></a>

### The line under your name

Each CV and letter has a line under your name with [the kind of work the advert is for](application-rules.md#the-line-under-your-name). It is put there for you, so your master CV needs none.

To choose its place, give your own line the class `headline`, above the first `<h2>`. Its words are replaced in each draft, and the master keeps them:

```html
<p class="headline">Learning designer</p>
```

Give that class to a line with nothing else in it. One with your name, a link or a phone number is left as it is, and the headline gets a line of its own.

A line right under your name that is only one of your `job_titles` is replaced too. Without such a line or that class, the headline goes below your name, which has to be in an `<h1>`.

<a id="its-fonts-images-and-layout"></a>
<a id="write-your-own-css"></a>
<a id="your-own-css"></a>

## Your own CSS

If you know CSS, you can shape the whole page yourself, fonts, images and layout included: [Your own CSS](your-own-css.md) says how.

---

[All guides](README.md)
