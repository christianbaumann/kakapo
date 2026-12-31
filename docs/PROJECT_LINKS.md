# Open a shared project

In a build with project links, choose **Projects → + → New Project → Open Project Link…**. Paste a direct HTTPS file address, a browser share link or a Kakapo app link and choose **Review link**. Check the filename and host before choosing **Download and open**. Cancel leaves your project in place.

To try it with the bundled example, copy this address.

```text
https://raw.githubusercontent.com/xiaozealer/kakapo/main/docs/media/last-train.vsproj
```

**Last Train Home** opens with four editable tracks. The saved takes work without downloading a model.

## Share your own work

1. Choose **Share** on the timeline. Check the track, clip and take counts, estimated media size and whether the project includes video. Choose **Include alternate takes** if the recipient needs them.
2. Choose **Save .vsproj**. Check permissions and licences before sharing. Even the default copy can include complete recordings behind trimmed clips, source media, prompts and notes.
3. Send the file directly, or host it yourself at a direct public HTTPS address ending in `.vsproj` on port 443. Links support downloads up to 512 MiB. Use the raw file address (on GitHub, choose **Raw**). Avoid sign-in pages, credentials, query parameters and temporary links.
4. Paste the file address into **Share** and choose **Copy link**. Send that browser link to the recipient. Kakapo does not upload or test your file. Anyone with the link can see the file address and download the project.

[Example browser link for Three Knocks](https://xiaozealer.github.io/kakapo/open/#url=https%3A%2F%2Fxiaozealer.github.io%2Fkakapo%2Fthree-knocks%2FThree-Knocks.vsproj)

The static page reads the address from the URL fragment in the browser. It shows the host and path and waits for **Open in Kakapo**. No agent key is needed. If your system has no app handler, paste the browser link into **Open Project Link**. You can also download the file yourself and use **Projects → + → New Project → Open Project File**. This works for audio projects on v0.6.1.

For a custom site, you can also use a direct app link with a download fallback.

```html
<a href="kakapo://open?url=https%3A%2F%2Fraw.githubusercontent.com%2Fxiaozealer%2Fkakapo%2Fmain%2Fdocs%2Fmedia%2Flast-train.vsproj">Open in Kakapo</a>
<a href="https://raw.githubusercontent.com/xiaozealer/kakapo/main/docs/media/last-train.vsproj">Download project</a>
```

## What the link permits

Opening a link presents a review. No request goes to the file host until you approve. The host and redirect destinations will see your IP address. The desktop handler passes the address to Studio and does not run commands or install plugins. Studio checks each destination, streams the download to temporary storage and opens it through the local archive importer. Every import creates a new project. Unsaved work stays in the existing project.
