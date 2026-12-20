
# Lumen [![License](https://img.shields.io/badge/license-CC--NC--SA%204.0-green)](http://creativecommons.org/licenses/by-nc-sa/4.0/)

Lumen is a Kodi 21 (Omega) skin for a living-room HTPC that runs like an appliance: a spotlight home screen, rich TV show and episode pages, and launchers for apps that run outside Kodi.

## Screenshots

![Home screen: spotlight carousel with weather and clock](docs/screenshots/home.jpg)

| Film page | TV show page |
|---|---|
| ![Film page with Play, Choose link and Rescrape](docs/screenshots/film-info.jpg) | ![TV show page](docs/screenshots/show-info.jpg) |
| **Episode page** | **Search** |
| ![Episode page](docs/screenshots/episode-info.jpg) | ![Search with suggestion chips and results](docs/screenshots/search.jpg) |

## Credits

Lumen is based on **[Arctic Fuse 3](https://github.com/jurialmunkey/skin.arctic.fuse.3)** by **jurialmunkey**. Almost all of the code and design here is his work. If you like this skin, please support the original.

Changes from Arctic Fuse 3 are listed in [CHANGES.md](CHANGES.md).

The interface font is [Figtree](https://github.com/erikdkennedy/figtree) (SIL OFL 1.1). A few symbols Figtree lacks (the ⌄ dropdown arrow, ★ and some spaces) are copied into it from [Inter](https://github.com/rsms/inter) (SIL OFL 1.1) by `extras/tools/figtree_add_symbols.py`.

## Licence

Like Arctic Fuse 3, this work is licensed under the Creative Commons Attribution-NonCommercial-ShareAlike 4.0 License. To view a copy of this license, visit http://creativecommons.org/licenses/by-nc-sa/4.0/
or send a letter to Creative Commons, 171 Second Street, Suite 300, San Francisco, California, 94105, USA.

## Requirements

Kodi 21 (Omega) or later. The dependencies are the same as Arctic Fuse 3: script.skinvariables, script.texturemaker, TMDb Helper, the arctic resource image packs and resource.font.robotocjksc, all from the jurialmunkey repository.

## Development

- `main` is always installable. Work happens on `feature/*` branches and lands through pull requests.
- Upstream changes come in on `upstream/sync-<date>` branches from the `upstream` remote (`jurialmunkey/skin.arctic.fuse.3`, branch `omega`).
- Tag `vX.Y.Z` to build a release zip.
