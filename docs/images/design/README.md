# Design diagrams

Keep each editable source beside its PNG here. Use the names in `docs/DesignSpec.md`. The 32 figures (once PR #199 merges) comprise `architecture`, `components`, twelve class drawings (`cmp-01-class`, `cmp-01-class-support`, `cmp-02-class`, `cmp-03-class`, `cmp-04-class`, `cmp-04-class-schemas`, `cmp-04-class-text-edit`, `cmp-05-class`, `cmp-05-class-types`, `cmp-06-class`, `cmp-07-class`, `cmp-08-class`), thirteen sequence drawings (`uc-01-sequence` through `uc-11-sequence`, plus `uc-13-sequence` and the planned `uc-14-sequence`) and five `dfd-level-*` drawings.

## Mermaid

Write UTF-8 `.mmd` files. From the repository root in PowerShell, set the stem and render with the shared 18 px Helvetica/Arial theme, white background and 2× scale. Leave the theme in the config file. The CLI shrinks a diagram wider than 784 px, which makes its labels smaller. For a wide diagram, set `useMaxWidth: false` in the frontmatter of the `.mmd` file, under `flowchart`, `sequence` or, for class diagrams, `state`. Layout settings and a larger font for a dense class diagram also go there.

```powershell
$base = 'docs/images/design/cmp-02-class'
$config = 'docs/images/uc/mermaid-config.json'
npx.cmd --yes --package=@mermaid-js/mermaid-cli@12.2.0 mmdc -c $config -i "$base.mmd" -o "$base.png" -b white -s 2
```

Use `flowchart` for architecture and packages, `classDiagram` for classes and `sequenceDiagram` for interactions. Show visibility, types, operation signatures and multiplicities. Use `«utility»` for function modules and `«React component»` for UI components.

Draw each schema file in `backend/app/schemas/` in one class diagram only. Other diagrams show just the class name.

| Component | Schema files |
| --- | --- |
| CMP-02 | `auth.py`, `admin.py` |
| CMP-03 | `candidate.py`, `place.py` |
| CMP-04 | `trip.py`, `llm_route.py`, `llm_edit.py`, `text_edit.py` |
| CMP-05 | `route.py` |
| CMP-06 | `stored_route.py`, `manual_edit.py`, `transit.py` |

Match service calls to class operations and label HTTP calls with method, path and response status. Use the Spec §3.4 branch IDs in `alt` or `opt` frames. Mark planned parts with their issue numbers in both views.

## Data flow diagrams

Edit only the `.drawio` copies here. Retain Gane & Sarson shapes, Helvetica, existing sizes and colours. In diagrams.net choose File → Export as → PNG, crop to the drawing, set 200% zoom and a white background, then save with the same stem. Check child inputs and outputs against the parent.

## Check the page

Once the PNG exists, replace the filename line with a Markdown image such as `![UC-01 registration](images/design/uc-01-sequence.png)`. Keep Mermaid source outside the report. Run `uv run --with markdown python scripts/export_pdf.py docs/DesignSpec.md ..\export`. Inspect the A4 PDF at actual size. Aim for 10 pt labels and keep every label at least 7 pt. Shorten labels or simplify the diagram if it is crowded.
