# Open a shared project

In a build with project links, choose **Projects → + → New Project → Open Project Link…**. Paste a direct HTTPS address or a Kakapo link and choose **Review link**. Check the filename and host before choosing **Download and open**. Cancel leaves your project in place.

To try it with the bundled example, copy this address.

```text
https://raw.githubusercontent.com/xiaozealer/kakapo/main/docs/media/last-train.vsproj
```

**Last Train Home** opens with four editable tracks. Solo one track, then move a sound and play the scene again. The saved takes work without downloading a model.

## Share your own work

Choose **⋯ (Project actions) → Save Project File**. Even **Only the takes in use** can include full source recordings behind trimmed clips, prompts and notes. Check recording permissions, model licences and any private material before sending a copy.

**To send a file**, give the recipient the `.vsproj` directly. They can use **Projects → + → New Project → Open Project File**. This also works in v0.6.1.

**To make a link**, use a build with project links. No external agent access or temporary key is needed.

1. Host the resulting `.vsproj` file somewhere you trust. Use a direct public HTTPS download on port 443, up to 512 MiB. Kakapo does not upload files for you.
2. Choose **Projects → + → New Project → Open Project Link…**, paste the address and choose **Copy Kakapo link**. Anyone with the link can see the original address, including its query string. Keep private credentials out of the URL.
3. On a web page, use the Kakapo link behind an **Open in Kakapo** button. Include the original HTTPS file link for anyone without an app handler. A raw AppImage may have no registered handler. If the system drops a long link, paste it into Studio. For networks requiring a proxy, download the file in your browser and choose **Open Project File**.

An example button and fallback for a share page follow.

```html
<a href="kakapo://open?url=https%3A%2F%2Fraw.githubusercontent.com%2Fxiaozealer%2Fkakapo%2Fmain%2Fdocs%2Fmedia%2Flast-train.vsproj">Open in Kakapo</a>
<a href="https://raw.githubusercontent.com/xiaozealer/kakapo/main/docs/media/last-train.vsproj">Download project</a>
```

## What the link permits

Opening a link presents a review. No request goes to the file host until you approve. The host and redirect destinations will see your IP address. The desktop handler passes the address to Studio and does not run commands or install plugins. Studio checks each destination, streams the download to temporary storage and opens it through the local archive importer. Every import creates a new project. Unsaved work stays in the existing project.
