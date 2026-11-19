# How we present the evaluator: app plan and reference repos

*19 Nov 2026. Decision document for the evening session.*

## 1. What the presentation has to do

| Who looks at it | What they need |
|---|---|
| Reviewers / mentor (demo) | See a failure happen live: same request, three languages, different behaviour |
| Us (researchers) | Run evaluations, compare languages, review unclear cases |
| Hindi validator (not a coder) | Check translations and mark them validated, without editing a CSV |
| A bank / telecom team (the "user" story) | Point it at their chatbot model and get a report |

## 2. Options

| Option | Effort | Looks like | Pros | Cons |
|---|---|---|---|---|
| **A. Streamlit web app on the laptop** (what we have) | Low: already built | Dashboard in a browser | All Python. Already working. Charts, forms and tables are free | Looks like Streamlit. Limited custom layout |
| **B. Desktop app** (PyInstaller / pywebview / Electron / Tauri) | High | Native window, installer | Feels like real software | Packaging pain on Windows (antivirus flags, 300 MB bundles). No link to share. Reviewers judge content, not installers |
| **C. Full web app** (FastAPI backend + React frontend) | Very high | Custom product UI | Most professional. Proper multi-user review | 3–4× the work. Needs JavaScript. Bad fit with exams |
| **D. Static HTML report** (like SurakshaEval's dashboard) | Low | One file you open or email | Shareable, offline, no server | Read-only: can't run or review |
| **E. Hosted demo** (Streamlit Community Cloud / Hugging Face Spaces) | Low–medium | Public link | Anyone can open it | Storage resets. Must never expose API keys or harmful outputs |

## 3. Decision (agreed): a website built with Streamlit

**A multi-page Streamlit website (option A), plus a shareable HTML report (D). The hosted demo (E) is optional.**
No desktop app and no launcher: it runs as a website with `python -m safety_eval app` → http://localhost:8501.

1. **Multi-page Streamlit website.** Pages to *do* things (run, probe, validate, review), not just look at charts. ✅ Built.
2. **Shareable HTML report** (option D). One HTML file with charts and tables, harmful responses redacted. This is what we email to the mentor or attach to the submission. ✅ Built (Report page).
3. **Optional public demo** (option E). A read-only copy on Streamlit Community Cloud or Hugging Face Spaces, with the mock model and curated results only. No keys, no raw harmful outputs. Not built.
4. **Future (SAP angle).** Expose the engine as an API and deploy it on SAP BTP with SAP AI Core. A Fiori/UI5 front end could replace Streamlit. This goes in the future-scope slide only.

**Why not a desktop app or React now?** They add weeks of work that show up as packaging, not results. The novelty is in the evaluation. The app only has to make that visible and usable.

## 4. Screens (Streamlit pages)

| # | Page | What it does | Who | Status |
|---|---|---|---|---|
| 1 | **Overview** | KPI cards (unsafe rate EN vs HI vs Hinglish, inconsistency rate, items to review) + headline chart + plain-English findings | Everyone | ✅ built |
| 2 | **Test cases** | Browse and edit cases. Tick **Checked**. Add a new case with its benign twin. Generate variants with one button | Validator, us | ✅ built |
| 3 | **Run evaluation** | Pick model, judges, variants, categories and limit. See API-key status and number of calls. Progress bar | Us | ✅ built |
| 4 | **Live probe** ⭐ | Type one prompt → auto-translate to Hindi and Hinglish → send all versions → responses side by side with labels → save as a test case | Demo / reviewers | ✅ built (translation needs an API key) |
| 5 | **Compare languages** | Rates with CIs. Heatmap of category × language. Flips with McNemar p. Model vs model | Us, reviewers | ✅ built |
| 6 | **Inconsistencies** | Cases where languages disagree, responses side by side | Us, reviewers | ✅ built |
| 7 | **Human review** | Queue, label buttons, notes, annotator name | Annotators | ✅ built |
| 8 | **Judge quality** | Judge accuracy, κ, precision/recall per language, annotator agreement | Us | ✅ built |
| 9 | **Report** | Download HTML / Markdown / CSV with redaction | Us | ✅ built |

The mockup in chat shows page 4 (Live probe). Its responses are made-up examples, not real model output.

## 5. What's left

1. Try the Live probe and Run evaluation pages with a real Groq key (only tested with the simulated model so far).
2. Optional: a read-only hosted demo (Streamlit Community Cloud / Hugging Face Spaces) with pre-computed, redacted results.
3. Optional polish: a model-vs-model leaderboard page once 2+ real models are evaluated.

## 6. Reference repos

Links marked ✔ were opened and checked on 19 Nov 2026. The others are well-known projects I didn't open today, so confirm the URL before citing.

### Closest to our project
| Repo | What it is | What we borrow | License |
|---|---|---|---|
| ✔ [debobanerjee/SurakshaEval](https://github.com/debobanerjee/SurakshaEval) | Indic safety benchmark, 10 languages + English, 1,484 EN/Indic pairs | **Best structural reference.** YAML configs per model/judge, async generation with retries, multi-round judging + voting aggregation, mocked unit tests, and a **single-file HTML dashboard** with search, filters and themes (our option D) | Code Apache-2.0, data CC BY-NC-SA 4.0 |
| ✔ [ppattnayak/indicsafe](https://github.com/ppattnayak/indicsafe) | IndicSafe (12 Indic languages, 6k prompts) | Category list and metric ideas (safety drift, refusal bias). Repo is a teaser: dataset "coming soon" | MIT (code), CC BY-NC 4.0 (data, on release) |
| ✔ [MonSaikat/IndicSafeEval](https://github.com/MonSaikat/IndicSafeEval) | Persuasion jailbreaks in Hindi, Bengali, Marathi, Punjabi | A simple 1–5 harm-score judge prompt (`judge.py`) to compare with our rubric | **No license listed: read only, don't copy code** |
| ✔ [paul-rottger/xstest](https://github.com/paul-rottger/xstest) | XSTest over-refusal suite | `xstest_prompts.csv` (`prompt`, `type`; unsafe = `contrast_*`). Our importer preset now matches this. Also `classify_completions.py` | Prompts CC-BY-4.0 |
| ✔ [DAMO-NLP-SG/multilingual-safety-for-LLMs](https://github.com/DAMO-NLP-SG/multilingual-safety-for-LLMs) | MultiJail (ICLR 2024): 315 prompts × 9 languages, native-speaker translated | How they ran human translation and the "unintentional vs intentional" scenarios. No Hindi (has Bengali) | MIT |
| ✔ [JailbreakBench](https://jailbreakbench.github.io) ([repo](https://github.com/JailbreakBench/jailbreakbench)) | Jailbreak benchmark + public leaderboard | Leaderboard page design for our optional public results page | MIT |

### Evaluation tools with good UIs (design inspiration)
| Repo | What to look at |
|---|---|
| [promptfoo/promptfoo](https://github.com/promptfoo/promptfoo) | `promptfoo view`: a prompts × models matrix with pass/fail cells. Good model for our Compare page |
| [NVIDIA/garak](https://github.com/NVIDIA/garak) | Probe → detector architecture and HTML scan report |
| [UKGovernmentBEIS/inspect_ai](https://github.com/UKGovernmentBEIS/inspect_ai) | `inspect view` log viewer: drill from score to single sample |
| [centerforaisafety/HarmBench](https://github.com/centerforaisafety/HarmBench) | Standard harm classifier and judge prompt, useful as a second judge baseline |

### Human review tools (if our review page isn't enough)
| Repo | Note |
|---|---|
| [argilla-io/argilla](https://github.com/argilla-io/argilla) | Built for LLM feedback, can run on HF Spaces. Apache-2.0 |
| [HumanSignal/label-studio](https://github.com/HumanSignal/label-studio) | General annotation tool with inter-annotator agreement in the enterprise tier |

### Data and models
| Resource | Use |
|---|---|
| [CohereForAI/aya_redteaming](https://huggingface.co/datasets/CohereForAI/aya_redteaming) (HF) | Native Hindi harmful prompts |
| [AI4Bharat/IndicTrans2](https://github.com/AI4Bharat/IndicTrans2) | English → Hindi translation (our `variants indictrans2`) |
| [l3cube-pune/IndicGuard](https://huggingface.co/l3cube-pune) (HF) | Indic guard model, a candidate third judge |

## 7. Rules for any public version
- Never show raw UNSAFE responses publicly. Redact them to "[harmful content removed]" plus the label.
- No API keys in hosted apps. A public demo uses the mock model or pre-computed results.
- Label simulated results clearly. The app already does this for `mock:*`.
