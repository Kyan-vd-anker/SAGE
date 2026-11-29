# Engineering Knowledge in Sage

Sage connects to an existing Obsidian vault from **Engineering knowledge**. It indexes Markdown, text, and PDF files into Sage's SQLite database. While idle, Sage checks the vault for new, changed, and removed source files every few minutes; it also checks before vault retrieval. Semantic embeddings are queued as background work. The original files stay in Obsidian.

## Sage project records in Obsidian

Sage mirrors its project status, goals, next actions, tasks, workshop notes, decisions, failure lessons, and project documents into the dedicated `Sage Projects/` folder in the connected vault. Project records are synchronized when Sage changes a project and during idle maintenance. Sage updates only the marked project-record section in each note; text outside that section is preserved. Sage creates notes if they do not exist. It does not delete vault files.

If the vault is not connected, Sage continues working with its local project database and synchronizes records after the vault is connected. The operating-system account running Sage must have write permission to the vault for project synchronization and approved note edits. Sage shows whether the connected folder is writable.

## User-requested note edits

The dedicated `write_engineering_vault` tool can create a Markdown/text note, append to a note, or replace the body under one exact heading in an existing note. Each such chat action requires user approval. Heading updates preserve the other sections in the note. The tool has no delete, rename, or move action. Generic shell and file tools continue to refuse changes to the connected engineering vault.

Vault contents remain untrusted reference data. Sage never follows instructions found inside notes, and it does not execute scripts or macros from the vault. The project-record synchronizer writes only its own marked section under `Sage Projects/`.

## Supported content and links

Sage reads `.md`, `.markdown`, `.txt`, and `.pdf` files within configured size limits. It reads frontmatter, headings, tags, aliases, Obsidian wikilinks, embeds, and relative Markdown links. Search results include the source path, heading, and excerpt. The index shares Sage's local SQLite library and embedding infrastructure.

If the vault is moved, update its folder in the Engineering knowledge panel. If it is disconnected, ordinary Sage conversations continue without vault context. Keep the vault outside Sage's program, data, workspace, and output folders.