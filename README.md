# Winner Reveal (FPP plugin)

Reveals a contest's winners on an LED matrix, one screen at a time:

1. **Intro**: "And the winners are..." over twinkling lights
2. **3rd place**: family name and guess
3. **2nd place**: family name and guess
4. **The real number**: counts up from 0, slowing as it gets close, then flashes
5. **Winner**: the title flashes red, green and gold over confetti, with the name and guess

Text is sized to fill whatever matrix you choose. A name too long for its line slides across so it can be read in full.

It works next to [Show Marquee](https://github.com/chergenroeder/fpp-showmarquee) and [Matrix Scroller](https://github.com/chergenroeder/fpp-matrixscroller). While the reveal plays it turns off the output of whichever of them is on, stops any scrolling text effect on the matrix, and turns each one back on afterwards. A plugin that was already off stays off. Each pause has its own switch on the plugin page.

**Sharing a matrix with Matrix Scroller:** while its output is off, Matrix Scroller turns its own overlay model off about once a second. The reveal turns the model back on within a second, but on the same model that can show as a brief flicker. To avoid that, give the reveal its own overlay model: in FPP, under Input/Output Setup → Pixel Overlay Models, add a model covering the same channels as the matrix (same start channel, width, height and layout) and choose that model here.

## Install

In FPP, open **Content Setup → Plugin Manager** and install from this address:

```
https://raw.githubusercontent.com/chergenroeder/fpp-winnerreveal/main/pluginInfo.json
```

Then open **Content Setup → Winner Reveal**.

## Set up (once)

On the right of the plugin page:

- **Matrix**: choose the overlay model for your matrix.
- **Results feed**: the address of your contest site's results feed and its token. The token is saved on the player (in `plugindata/`, readable only by root) and is never shown again.
- **Screens**: the words, colours and seconds for each screen. The light count screen counts up for its own number of seconds and then holds.
- **When the reveal ends, turn on**: whichever of Show Marquee and Matrix Scroller was on before, *Matrix Scroller only*, *Show Marquee only*, or nothing. Pick one by name if only one of them should ever run at a time.
- **Animation frames/s**: how many times a second the matrix is redrawn (the smoothness of the count-up and the sparkles). 20 is plenty.
- **At the end**: go blank after the winner's time; go blank **and start a playlist** (your main show, for example); or keep the winner up until **Stop**.
- **End the reveal when another playlist starts** (on by default): on the winner screen, or while Step is waiting, starting any other playlist (your main show) clears the reveal and hands the matrix back.

Press **Save settings**. Previews of every screen, at your matrix's size, appear under the Play buttons.

## Test mode

Use test mode to check everything before the night without touching the real results:

1. Turn on **Test mode** at the top of the plugin page, or run the FPP command **Winner Reveal - Test Mode** (On).
2. The plugin checks the results feed right away and again every 30 seconds. The line beside **Check connection** says whether the feed is reachable and the token is accepted, whether voting is closed, how many eligible entries there are, and whether the light count is set. **Check connection** also works outside test mode.
3. The list shows **made-up test names and a made-up light count**, so a test in front of the public never shows real families or the real number. The names are holiday names (The Twinkle Family, The Gingerbread Family, ...), and the count is anywhere from 5,000 to 60,000. With **New random names and light count every time it plays** ticked (the default), every Play, whether from the page, an FPP command or a playlist, draws a fresh set. **New random test names** draws one now. To use your own test names instead, untick that box, type them in, and **Save lineup**.
4. **Play**, the FPP commands and your playlist all play the test names, so you can check the matrix, the timings, the Show Marquee and Matrix Scroller hand-off, and the playlist itself.
5. Turn test mode off. The real lineup is exactly as you left it. In test mode, **Fetch results** only checks the connection and never changes the real lineup.

## On the night

1. When voting closes and the real number is set on the site, press **Fetch results**. It loads up to 10 families in order, closest first, and the real number. The FPP command **Winner Reveal - Fetch Results** does the same.
2. **Untick any family that isn't there.** The next closest family moves up. *Who will be shown* lists the winner, 2nd and 3rd as they'll appear.
3. To type the lineup in by hand, or fix it, edit any name, guess or the real number, use **Add a family**, then **Save lineup**. Nothing at showtime needs the internet once the lineup is saved.
4. Play it:
   - **Play (Auto)** runs every screen on its timer.
   - **Play (Step)** shows each screen until **Next**, so the announcer can set the pace.
   - **Stop** ends the reveal right away.
5. When the contest is over, press **Clear all names**.

## FPP commands

| Command | What it does |
|---|---|
| `Winner Reveal - Play` (Auto / Step) | Starts the reveal. Pauses Show Marquee while it plays, if that option is on. |
| `Winner Reveal - Next` | Moves to the next screen. After the last screen, it ends the reveal. |
| `Winner Reveal - Stop` | Blanks the matrix, turns the model off and brings Show Marquee back. |
| `Winner Reveal - Fetch Results` | Loads the lineup from the results feed. In test mode it only checks the connection. |
| `Winner Reveal - Test Mode` (On / Off / Toggle) | Plays your test names instead of the real lineup, and checks the feed every 30 seconds. |
| `Winner Reveal - Start` | Starts the background program if it isn't running. |

**In a playlist**, a single **Winner Reveal - Play** command entry is enough. That playlist ends at once, but the reveal keeps playing on its own until its end. The reveal draws on its overlay model, so a sequence can keep playing underneath. Show Marquee and Matrix Scroller are paused and resumed automatically. The command returns at once, so if the next entry has to wait for the reveal to finish, add a Pause for the length shown on the plugin page ("Auto mode runs about N seconds").

### A reveal that starts the show

Make a playlist named "Winner Reveal" whose only entry is the FPP Command **Winner Reveal - Play** (Auto), and start it by hand. Then either:

- **The show starts by itself:** set **At the end** to *Go blank, then start a playlist* and choose your main show. When the winner's time is up, the matrix clears, Show Marquee and Matrix Scroller come back, and the main show starts.
- **The winners start the show:** set **At the end** to *Keep the winner up until Stop* and leave **End the reveal when another playlist starts** ticked. The winner stays on the matrix until the main show is started (by hand, a button or a command), then the reveal clears itself.

### When the matrix is on a remote player

FPP can't run playlists on a remote, so the reveal playlist lives on the main show player and starts the plugin over the network.

1. **On the remote (the player with the plugin):** in **Main show player**, type the main player's name or IP address (e.g. `FPP-Show.local`) and press **Save settings**. Its playlists then appear under *Playlist to start*, and the "start a playlist" ending and "end when another playlist starts" both act on the main player.
2. **On the main player:** create a playlist (e.g. "Winner Reveal") with one entry, of type **FPP Command**, command **URL**:
   - URL: `http://FPP-Matrix.local/api/plugin/fpp-winnerreveal/play` (use the remote's IP address if `.local` names don't resolve)
   - Method: `POST`
   - Post Data: `{"mode":"auto"}`, or `{"mode":"step"}`

   Next and Stop work the same way, with `.../next` and `.../stop` and no post data.

## Results feed format

`GET <address>` with the header `Authorization: Bearer <token>` returns:

```json
{
  "closed": true,
  "answer": 14210,
  "standings": [
    { "place": 1, "name": "The Smith Family", "guess": 14300, "diff": 90 }
  ]
}
```

`standings` are eligible entries, closest first. Only `name` and `guess` from each row, and `answer`, are used. An empty `standings` changes nothing, and the page says why (voting hasn't closed, or `answer` isn't set).

## Privacy

The plugin stores only what you fetch or type in: family names and guesses, in `/home/fpp/media/plugindata/fpp-winnerreveal/lineup.json`. **Clear all names** or uninstalling deletes them. It contacts the results feed only when you press Fetch or run the Fetch Results command.

## Development

```
python3 -m unittest discover -s tests
```

The tests run the daemon against a fake fppd (overlay buffer and API), a fake results feed and a fake Show Marquee.

The overlay output and the font lookup come from Show Marquee. GPL-3.0.
