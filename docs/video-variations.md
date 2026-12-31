# Every version of a video made by code

When a video is drawn by code, each version is only another set of options. So you can check hundreds of versions before you render one. This guide uses an ad for the toy shop. The files are in `examples/toyshop`: `ad.yaml` (the options), `ad.py` (the film and its checks), `ad_ideas.json` (headlines).

```
options ──> plan ──> check ──> render ──> look
          (instant) (instant)  (slow)    (a person)
```

## 1. Split the film into a plan and a drawing

The one thing that makes this work: a function that turns the options into a **plan**, and another that draws the plan.

```python
def plan(choice):      # sizes, start and length of every scene, lines of text, colours
def check(choice):     # judges the plan: {"problems": [...], "score": 87}
def draw(choice):      # makes the film from the plan
```

What the check can see in the plan alone:

| Question | How |
|---|---|
| Does the text fit? | letters × width of a letter against the frame without its margin |
| Is there time to read it? | about 0.3 seconds per word plus half a second |
| Can it be seen? | contrast of text and background, at least 4.5 |
| Is the length right? | the scenes add up |
| Does the order make sense? | a `never` line: no offer before the product |

## 2. Name the options

```yaml
options:
  format: [tall, square, wide]
  length: [6, 15, 30]
  theme: [sunny, night, mint]
  ink: [black, white]
orders:
  scenes: [hook, product, offer]
subsets:
  badges: {of: [Free delivery, New], size: [0, 1, 2]}
ideas:
  headline: {ask: "The first line of a short ad for a toy shop, at most 8 words", keep: 3, max_probability: 0.1}
never:
  - scenes: {before: [offer, product]}
target: {format: tall, length: 15, theme: mint, ink: black, scenes: [hook, product, offer], badges: [Free delivery]}
weights: {format: 3, length: 2}
run:
  check: examples.toyshop.ad:check
```

Good options for a film: format, length, order of scenes, hook, headline, voice, language (long words!), music, pace, colours, captions on or off, product shot, end card.

## 3. Find what breaks

```
$ A="examples/toyshop/ad.yaml --ideas examples/toyshop/ad_ideas.json --seed 1"
$ journey-explorer vary $A --pick pairs
3,888 combinations exist (1,944 ruled out by never), 17 tried: 6 passed, 11 failed, 1,927 not tried.
```

17 versions, and every two values have met. Add `--confirm 60` and it also names causes, such as `cause: theme=night, ink=black`, with a few more tries. That is the way for slow renders. The check costs nothing here, so try them all:

```
$ journey-explorer vary $A --pick all
3,888 combinations exist (1,944 ruled out by never), 1944 tried: 558 passed, 1386 failed, 0 not tried.
suspect: theme=night, ink=black: in 324 of 1386 failures and in no pass
suspect: theme=mint, ink=white: in 324 of 1386 failures and in no pass
suspect: theme=sunny, ink=white: in 324 of 1386 failures and in no pass
```

Three pairs of colours never work. Put them in `never`, or let the theme choose the ink.

## 4. Find what fits

```
journey-explorer vary $A --pick nearest --limit 10    # closest to the brief in `target`
journey-explorer vary $A --pick best --limit 200      # follow the score
journey-explorer vary $A --pick spread --limit 6      # six that differ as much as possible
```

`best` finds a version with the top score here after 20 tries instead of 1,944. In general it finds a good one, not surely the best of all.

## 5. Render only those

Save the plan of the ones you want, then render them:

```
journey-explorer vary $A --pick nearest --limit 5 --out chosen.json
```

Or let `vary` do the rendering, with a second file whose `run` is a command. `{file}` holds the options as JSON, `{id}` names the version.

**The toy shop ad**, an SVG that plays in the browser:

```yaml
options: {format: [tall, wide], length: [15], theme: [mint], ink: [black], headline: [Made to be dropped], scenes: [[hook, product, offer]], badges: [[New]]}
run:
  command: python -m examples.toyshop.ad {file} ad-{id}.svg
```

**[Remotion](https://www.remotion.dev/docs/cli/render)**, which reads its props from a JSON file:

```yaml
options: {format: [tall, wide], length: [6, 15], headline: [Play starts here]}
orders: {scenes: [hook, product, offer]}
run:
  command: npx remotion render src/index.jsx Ad out/{id}.mp4 --props={file}
  timeout: 600
```

In the composition, `calculateMetadata` turns the props into width, height and length:

```jsx
calculateMetadata={({props}) => ({
  width: SIZES[props.format][0], height: SIZES[props.format][1], durationInFrames: props.length * FPS,
})}
```

**Anything else** (ffmpeg, Manim, MoviePy, Blender): write a small script that reads the JSON file and calls it. If the script ends with an exit code other than 0, the version has failed. To judge the finished file, let the script print a last line such as `{"problems": ["no sound"], "score": 70}`.

Start with `--limit 2`. If the program leaves the machine idle, add `--jobs 4`; Remotion [advises against](https://remotion.dev/docs/dataset-render) more than one render at a time. After an interruption, `--resume` goes on where it stopped.

## 6. Fresh headlines

```
journey-explorer ideas examples/toyshop/ad.yaml --count 20
```

Give the printed request to a language model and save its answer as JSON. For more variety, ask for [angles first](guide.md#5-creative-ideas-by-verbalized-sampling). `max_probability: 0.1` leaves out what everybody would say ("Play starts here"), and `vary` tests the rest with every format and length, so a clever line that does not fit is found at once. More in the [guide](guide.md#5-creative-ideas-by-verbalized-sampling).

## 7. Test the way a video is made, too

Making videos is a journey: somebody writes, somebody approves, something gets published. The same tool checks that nothing goes out that was not approved.

```yaml
actors: [Writer, Reviewer, Publisher]
entities:
  Ad:
    states: [draft, rendered, approved, published]
    initial: draft
    final: [published]
events:
  render: {actor: Writer, entity: Ad, from: [draft, approved], to: rendered}
  approve: {actor: Reviewer, entity: Ad, from: rendered, to: approved}
  send_back: {actor: Reviewer, entity: Ad, from: rendered, to: draft}
  publish: {actor: Publisher, entity: Ad, from: approved, to: published}
rules:
  - {id: V1, text: What is published is the version that was approved, ref: "Agreed with the owner"}
sometimes: ["Ad:approved-publish", "Ad:approved-render"]
wrong_actor: true
```

`approved -> render` is the interesting one: whoever renders again after the approval must get it approved again.

## What the numbers do not say

The checks find versions that are broken. The score finds versions that are easy to read. Neither knows whether people like the film. Use the tool to get from two thousand versions to five good ones, and let people choose among the five.
