# Content queue

Drop files here to prepare a post for publishing.

## How it works

- Put an **image** (JPG/PNG) or a **video** (MP4) in this folder.
- Add a matching **caption JSON** file next to it, for example
  `my-post.json`:

```json
{
  "caption": "Har din, thoda gyaan! #facts #gk",
  "platforms": ["facebook", "instagram"],
  "image": "my-photo.jpg"
}
```

- Then publish from the repo's Actions tab (**Publish** workflow) using the
  caption and the file path (e.g. `content/my-photo.jpg`), or run the
  scripts locally as documented in the main README.

## Notes

- **Instagram needs a public HTTPS URL** for the image — a file in this
  folder alone is not enough. Upload the image somewhere public first and
  pass that URL to the Publish workflow's `image_url` input.
- **YouTube uploads default to `unlisted`** in the workflow; choose
  `public` only when the video is ready to go live.
- No publishing schedule is defined yet — nothing in this folder is posted
  automatically. When a schedule is decided, it will be documented here.
