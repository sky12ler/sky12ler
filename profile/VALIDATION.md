# Validation report

Date: 2026-12-03 (Asia/Kuala_Lumpur)

## Repository safety

- Confirmed remote: `https://github.com/sky12ler/sky12ler.git`.
- Work completed on local branch `animated-profile-redesign`; nothing was pushed or merged.
- Original README backup: `C:\Users\User\AppData\Local\Temp\sky12ler-profile-backup\README.original.md`.
- Preserved pre-existing worktree state: tracked `Hii Zi Wei resume.pdf` remains deleted and untracked `Hii Zi Wei CV.pdf` remains untracked.
- No phone number, expected salary or credentials appear in the redesigned README/cards.

## Evidence checks

- Extracted all four CV pages with `pypdf` and checked education, CGPA, Jabil experience, skills, awards, leadership, project metrics and benchmark scope against the configured copy.
- Verified 19 public repositories through GitHub repository search. `LogiWise` is the only flagship project with a verified public repository; FYP, VeriCargo and Tariff Co-Pilot correctly link to the portfolio.
- Public GitHub REST refresh on 2026-12-03 returned 19 repositories, 10 followers and one repository star. Language shares are calculated from public owned non-fork repository bytes.
- Public achievement-page retrieval verified `YOLO`; no other official achievement is displayed.
- Contribution calendar and search metrics require authenticated API access and are marked unavailable in the local render. The workflow attempts the refresh using GitHub's repository token. An actual Actions run is still unverified.

## Automated checks executed

- Python 3.12.10 syntax compilation for `render.py` and `validate.py`.
- Animated render: 24 SVG cards, valid XML, no JavaScript, all expected README references present.
- Static render: 24 SVG cards; zero SVG `<animate>`, `<animateTransform>` or `<animateMotion>` elements remained.
- Animated output restored and revalidated after the static test.
- Final generated size: approximately 3.18 MiB across 24 cards.
- Workflow inspected for Python 3.12 setup, scoped triggers, `contents: write`, token handling, change-only commit, recursion guard and non-force push.

## Browser review

Rendered the actual SVGs in headless Chrome and reviewed header, chat, impact, technology orbit, statistics, languages, streak, contribution cards, awards, project, experience, other-projects and leadership layouts. Fixed chat clipping, technology-node transform loss and award text overflow.

Preview artifacts are intentionally outside the published repository:

- `C:\Users\User\AppData\Local\Temp\sky12ler-profile-preview\desktop-fixed.png`
- `C:\Users\User\AppData\Local\Temp\sky12ler-profile-preview\tablet-768.png`
- `C:\Users\User\AppData\Local\Temp\sky12ler-profile-preview\mobile-responsive.png`
- `C:\Users\User\AppData\Local\Temp\sky12ler-profile-preview\static-desktop.png`

## Known limitations

- The referenced `@sl.devspace` tutorial file was not attached. The implementation follows the detailed architecture and visual behavior in the supplied master brief, but tutorial-specific pixel parity could not be checked.
- Poppler was unavailable, so CV text was extracted and reviewed but its page layout could not be reliably rendered for visual inspection.
- Authenticated contribution, commit, pull-request and issue counts were unavailable locally. The cards display unavailable states until an authenticated refresh succeeds.
- FontTools validates embedded WOFF2 assets when installed by the workflow. The current cards embed compact Latin Fontsource files, not a separate exact-glyph subset for every individual SVG; this avoids fragile per-card font generation at the cost of roughly 2.2 MiB duplicated font data.
- GitHub image caching can delay visible daily updates. CSS reduced-motion rules work where the image context exposes the preference; `STATIC=1` is the deterministic no-animation option.
- GitHub Markdown cannot provide a true CSS breakpoint for paired 49% images. The cards scale through their SVG `viewBox`; the included local preview stacks paired cards below 700 px.
