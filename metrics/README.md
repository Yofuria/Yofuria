# Profile metrics

These badges share the same data on [my website](https://xiaobowang.com/) and [GitHub profile](https://github.com/Yofuria). [Citation history](https://xiaobowang.com/pages/citations.html) tracks individual papers and estimates the union of citing works using titles, DOIs and arXiv IDs.

The history starts on October 28, 2026. Paper-level tracking and cross-source matching began on December 14, 2026. Different versions of a publication can share a title. The report combines those records and counts a citing work once per cited paper in the combined view. Missing lists are marked as partial.

Optional [CiteBeat](https://github.com/sci-m-wang/CiteBeat) uploads use the GitHub Pages destination `Yofuria/Yofuria`, branch `main`, file `metrics/citebeat.json`. The workflow accepts a newer, complete Google Scholar or Semantic Scholar snapshot for the configured author. Combined estimates stay separate from the badge comparison.

**Scholar citations: 115** · Last successfully collected: 2026-12-14T10:39:27Z.

**Project stars: 791** across 8 listed open-source projects, including organization repositories. Each repository is counted once, using its stable GitHub ID. This is a project total, not stars owned by the personal account or a count of unique people.

| Repository | Stars | Last successfully checked (UTC) |
| --- | ---: | --- |
| [simple-agent-lab/RSIHub](https://github.com/simple-agent-lab/RSIHub) | 409 | 2026-12-14T10:42:15Z |
| [bigai-nlco/belief-context-graph](https://github.com/bigai-nlco/belief-context-graph) | 218 | 2026-12-14T10:42:15Z |
| [bigai-ai/ICE](https://github.com/bigai-ai/ICE) | 57 | 2026-12-14T10:42:15Z |
| [bigai-nlco/Awesome-AI-Memory](https://github.com/bigai-nlco/Awesome-AI-Memory) | 42 | 2026-12-14T10:42:15Z |
| [simple-agent-lab/simple-long-horizon-agent](https://github.com/simple-agent-lab/simple-long-horizon-agent) | 37 | 2026-12-14T10:42:15Z |
| [bigai-nlco/ReflectEvo](https://github.com/bigai-nlco/ReflectEvo) | 22 | 2026-12-14T10:42:15Z |
| [bigai-nlco/PoliCon](https://github.com/bigai-nlco/PoliCon) | 4 | 2026-12-14T10:42:15Z |
| [bigai-nlco/RAM](https://github.com/bigai-nlco/RAM) | 2 | 2026-12-14T10:42:15Z |

The workflow attempts updates twice daily at 00:00 and 12:00 China time (16:00 and 04:00 UTC), and supports manual runs. It compares Google Scholar and Semantic Scholar on every update and displays the larger count. The citations badge links to the corresponding author profile; ties prefer Google Scholar. A failed source keeps its previous value and timestamp. If it has no snapshot, the available source is used; if neither has valid data, all published output is left untouched.

To change the scope, edit [`config.json`](config.json). The list covers repositories linked from the website's publications/projects and GitHub profile. `LLM-Memory-Survey` is now `Awesome-AI-Memory`; the stable repository ID prevents duplicate counts after renames.

The website fetches [`stats.json`](stats.json); GitHub displays the generated light/dark SVGs. The workflow also updates the citations link in the profile README when the selected author profile changes. The Google Scholar crawler in the website repository uses SerpApi. Semantic Scholar uses its official API to sum citation counts across the complete author paper list, deduplicated by paper ID, matching the website's displayed total. The API's author-level `citationCount` can differ from that sum. Missing papers or invalid counts retain the previous successful snapshot. No additional API key is needed in this profile repository.
