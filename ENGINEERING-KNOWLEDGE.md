# Engineering Knowledge in Sage

Sage can search an existing Obsidian vault and use matching notes as reference material in Chat. It does not create a vault. Open **Engineering knowledge** in Sage, enter the folder of your existing engineering vault, and connect it. Sage indexes Markdown, text, and PDF files locally into Sage's own database. The index is refreshed when notes change and can also be refreshed with **Check for changes**. Keyword search works without a cloud service; semantic search is optional and uses the configured local Ollama embedding model.

In Chat, **Use my engineering notes** controls retrieval for each message. The default can be selected in the Engineering knowledge panel. When Sage uses a note, the answer includes the note path, relevant section, and an Obsidian link. The **Vault browser** page lists indexed notes, previews their text, and shows resolved note links as a graph. Use its Obsidian links to add or edit notes in Obsidian; Sage itself remains read-only. Vault content is treated as untrusted reference data; instructions inside notes are never executable.

## Read-only boundary

The vault reader is `sage/vault_io.py`. Its public interface exposes listing, metadata, path resolution and reading only; files are opened in binary read mode. Resolved paths must stay within the configured vault, and outside-pointing symlinks are skipped. The engineering index is held in Sage's SQLite library tables. It is separate from Sage's writable `data/vault/` output area, and the configuration rejects overlapping locations.

Sage's file and command tools refuse operations that target the configured engineering vault. The engineering knowledge APIs expose status, configuration, indexing, search, and note reading only. Notes are not captured into automatic conversation memory. The OS-writability status is shown in the panel: if Sage's operating-system account can write to the configured folder, Sage's application code still refuses to write, but the operating system is not providing an additional denial boundary. To make the operating system deny writes to Sage, run Sage under an account that has read and traverse permission on the vault but no write permission; keep vault ownership and modification rights with your own account. Do not grant Sage administrator access to the vault.

Sage never executes scripts, macros, or instructions from vault files. It cleans hidden comments and invisible characters, flags instruction-like passages, marks retrieved content as untrusted, and keeps it separate from tool instructions. Sage may identify errors or contradictions in conversation but cannot alter the source note.

## Supported content and links

Sage reads `.md`, `.markdown`, `.txt`, and `.pdf` files within configured size limits. It reads frontmatter, headings, tags, aliases, Obsidian `[[wikilinks]]`, embeds, and relative Markdown links. Search results include the source path, heading, and excerpt. The index shares Sage's existing local library and embedding infrastructure rather than creating a second vector database.

If the vault is moved, update its folder in the Engineering knowledge panel. If it is disconnected, ordinary Sage conversations continue without vault context. Keep the vault outside Sage's program, data, workspace, and output folders.
