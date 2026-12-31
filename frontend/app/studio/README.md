# Creative Studio

Open `/studio` for a new design, `/studio?post=<id>` for an existing post, or `/studio?media=<id>` for a library asset.

## Reading order

1. `page.tsx` creates the shell. `panels.tsx` contains the menus, command palette, splitters and dialogs.
2. `editor.ts` holds the project, version branches, formats, local saves and generation instructions. `conversation.tsx` owns the brief, messages, attachments and plan approval.
3. `useStudio.ts` loads the business, brand, post and assets. It calls the existing Studio API and consumes its newline-delimited event stream. `local-media.ts` stores guest uploads in IndexedDB.
4. `design.ts` paints the artboards and export layers. `canvas.tsx` handles selections and dragging. `publishing.tsx` and `timeline.tsx` handle the other formats.
5. `review.tsx` handles comments, checks, context and scheduling. `export-dialog.tsx` chooses files and assembles packages. `exports.ts` renders images, animations and video.

## Persistence and integration

- The browser saves project history, comments, layouts, extra caption fields, scripts, source offsets and schedule plans locally. Storage is scoped by user and business. Guest work is shared within this browser profile. Clearing site data removes local work. The ZIP contains project data and assets for backup.
- Server saves and approvals still use a single post. The current backend accepts image, video and reel designs. For carousel, social and writing requests, the editor uses the existing single-post generator and keeps additional format data locally. Use a dedicated project API for cross-device synchronization in the future.
- Long briefs go through the existing private file upload endpoint in ordered chunks of up to 8,000 Unicode characters. They share the eight-file limit with references. Stop aborts the browser stream. Remote job cancellation needs a server operation.
- The Context dialog shows recorded requests. User edits are grouped separately. Region edits send approximate coordinates in text. Exact mask editing, seed control and AI upscaling require model endpoints.
- Timeline exports use browser encoding. Preview volume does not affect exported files. Audio mixing and word-aligned transcription need additional integration. The original worker tools remain under Create.
- Only explicit approval returns an eligible post to the server calendar. Instagram delivery is opt-in. Other destinations, first comments and alt text require publisher integration. Local plans never trigger delivery.
