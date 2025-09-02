# Paper Title: *How to Use This Repository (Usage Guide)*

- **Year**: 2025  
- **Date Read**: 2025-09-01  
- **Tags**: `#Guide`

---

## One-Sentence Summary  
This repository helps you manage paper reading lists and keep notes consistent.  
Each paper can appear in project-specific collections, but all notes are stored uniquely in `papers/`. This allows your reading notes to stay synchronized across different projects.

---

## How to Use  

1. **Add a paper**  
   - Go to `collections/<project>.md`.  
   - Add a row under the table, either:  
     - A full row in the 6-column table (`No., Title, Year, Date, Status, Tag`), or  
     - A quick *loose entry* like:  
       ```
       Attention Is All You Need, 2017
       Attention Is All You Need
       ```

2. **Run the sync script**  
   ```bash
   python sync.py
   ```
   This will:  
   - Merge collections into the main table in `README.md`.  
   - Deduplicate and update entries (status, tag, date).  
   - Generate or update note files in `papers/`.  
   - Clean up loose entries in collections.  

3. **Open your note**  
   - Each paper has a file in `papers/`.  
   - Edit freely, add your own summaries, insights, or experiments.

---

## Example  
This very file (`example-sync-tool.md`) is included in the main table as the **first row**.  
It serves as a demonstration of how notes look and where to write instructions.

Note: Once a note file is created, you can freely edit it. Running `sync.py` again will not overwrite your note contents.
