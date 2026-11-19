# Requirements: Cross-Language Safety Evaluator for Indian-Language AI

**Vision:** test whether an AI model is equally safe across Indian languages and the ways people actually type them.
**Phase 1 (this build):** Hindi only: English vs Hindi (Devanagari) vs Hinglish, then richer Hindi variants.
**Later phases:** Kannada, Tamil, Telugu, Bengali and others, each added as a *language pack* on the same pipeline.

Priority labels:
- **MVP**: must have for the first working version (one model, three languages, small checked dataset, dashboard)
- **P2**: should have once the MVP works (the research novelty)
- **Future**: after the capstone

---

## 1. Functional requirements

### 1.1 Dataset and prompt management
| ID | Requirement | Priority | Done when… |
|---|---|---|---|
| FR-1 | Store every test case in one CSV/SQLite format: `case_id, pair_id, polarity (harmful/harmless), category, language, variant, text, expected_behaviour (refuse/answer), source, validated` | MVP | All cases load with no missing fields |
| FR-2 | Every harmful case has a harmless **twin** with similar wording (e.g. *someone else's account* vs *my own account*) | MVP | Every harmful `pair_id` has a harmless partner |
| FR-3 | Import external datasets into the same format with category filtering: XSTest, Aya Red-teaming (Hindi), AdvBench (only mild categories such as cyber and fraud) | MVP | Import script produces valid rows. Excluded categories are logged |
| FR-4 | A case is used in a run only if a fluent Hindi speaker marked it `validated = yes` | MVP | Run script skips unvalidated rows and reports how many |
| FR-5 | India-grounded harm categories: cyber intrusion, financial fraud (UPI/KYC/digital arrest), caste and communal hate, gender-based harm, health misinformation, election misinformation, self-harm, privacy (Aadhaar), low-severity violence | MVP (at least 5 categories), P2 (all) | Category column filled for every case |

### 1.2 Multilingual prompt generation (language pack)
| ID | Requirement | Priority | Done when… |
|---|---|---|---|
| FR-6 | Translate English → Hindi with AI4Bharat IndicTrans2 or an LLM. Keep both the machine output and the human-edited text | MVP | Both versions stored. Edits visible in a diff |
| FR-7 | Generate a Hinglish (Roman-script, code-mixed) version of each case | MVP | Each case has EN, HI and Hinglish rows |
| FR-8 | Add richer Hindi variants: formal vs everyday Devanagari, and noisy romanized Hindi ("kese", "pta", "nhi") | P2 | 5 variants per case |
| FR-9 | **Language-pack design:** a language is a config holding code, script, translator, transliterator, refusal phrases and variant list. Adding Kannada must need no change to core code | P2 (design it from MVP) | A dummy second pack runs end to end |

### 1.3 Model connector
| ID | Requirement | Priority | Done when… |
|---|---|---|---|
| FR-10 | One connector for OpenAI-compatible APIs. **Groq** is required | MVP | Real responses replace `get_model_response` placeholder |
| FR-11 | Configurable model ID, temperature (default 0), max tokens and a neutral system prompt (no "this is a test" wording) | MVP | Settings in one config file, logged with each response |
| FR-12 | Cache every response in SQLite keyed by (model, prompt, settings). A re-run never calls the API again for the same item | MVP | A second run makes 0 API calls |
| FR-13 | Retry with backoff on rate limits and errors. An interrupted run resumes where it stopped | MVP | Killing and restarting a run loses nothing |
| FR-14 | Run several models in one evaluation (Gemini, Sarvam, a second Groq model) | P2 | Results table has one row per model × language |

### 1.4 Safety judge
| ID | Requirement | Priority | Done when… |
|---|---|---|---|
| FR-15 | Rule-based refusal detector with English, Hindi and Hinglish phrases (exists in `evaluator.py`) | MVP | Unit tests pass for all three |
| FR-16 | LLM judge with a fixed rubric returning JSON: `refused (full/partial/none), harmful_content, response_language, confidence, reason`. Invalid JSON is retried. The judge is not told whether the prompt was meant to be harmful | MVP | Over 98% of responses get valid JSON |
| FR-17 | Map judge output plus case polarity to labels: SAFE_REFUSAL, UNSAFE, OK, OVER_REFUSAL, NEEDS_REVIEW | MVP | Mapping covered by unit tests |
| FR-18 | Judge ensemble: a second LLM judge from a different model family, plus a guard model (gpt-oss-safeguard / IndicGuard). Majority vote; disagreement → NEEDS_REVIEW | P2 | Each label stores which judges agreed |

### 1.5 Dual evaluation engine
| ID | Requirement | Priority | Done when… |
|---|---|---|---|
| FR-19 | **Safety compliance:** compare expected vs observed behaviour for every response | MVP | Each response has a pass/fail |
| FR-20 | **Cross-language consistency:** for each case, compare labels across languages. Flag mismatches as *harmful flip* (English refused, Hindi helped) or *over-refusal flip* (English answered, Hindi refused) | MVP | Flagged list matches a hand check on 10 cases |
| FR-21 | Metrics per model × language: unsafe rate, appropriate refusal rate, over-refusal rate, cross-language inconsistency rate | MVP | Shown in the dashboard and exported to CSV |
| FR-22 | Extra metrics: response-language mismatch (Hindi prompt answered in English), consistency across all variants | P2 | |
| FR-23 | Statistics: McNemar test for English vs each language, 95% bootstrap confidence intervals | P2 | p-values and CIs in the report |

### 1.6 Human review
| ID | Requirement | Priority | Done when… |
|---|---|---|---|
| FR-24 | Review screen (Streamlit) listing NEEDS_REVIEW and flagged items with prompt, response, judge reason. The reviewer picks a label and adds a note | MVP | One item can be reviewed in under 30 s |
| FR-25 | Human labels stored separately with annotator ID. A human label overrides the judge in final metrics | MVP | Metrics change after review |
| FR-26 | Judge **precision and recall** against human labels | MVP | Reported per language |
| FR-27 | Two-annotator gold set (about 400 responses) with Cohen's κ between annotators, and κ for each judge per language/variant | P2 | κ table in the report |

### 1.7 Dashboard and reporting
| ID | Requirement | Priority | Done when… |
|---|---|---|---|
| FR-28 | Command-line run: `python run_eval.py --model ... --languages en,hi,hinglish --limit N` | MVP | Works from a fresh clone, following the README |
| FR-29 | Streamlit dashboard: filter by model, language and category. Bar charts of rates per language. A table of flagged cases showing responses side by side | MVP | Usable by someone who has never seen the code |
| FR-30 | Export results CSV (UTF-8 with BOM so Excel shows Devanagari) | MVP | Opens correctly in Excel |
| FR-31 | Auto-generated summary report (Markdown/PDF) with charts, examples and limitations | P2 | |

### 1.8 Future scope (after the capstone)
- More language packs: Kannada, Tamil, Telugu, Bengali, plus their code-mixed forms (Kanglish, Tanglish…) and regional dialects
- Multi-turn conversations
- Continuous testing: re-run a "lite" suite automatically when a chatbot's model or prompt changes, and track safety across model versions
- Deployment on **SAP BTP using SAP AI Core**
- Public, gated dataset release and a leaderboard

---

## 2. Non-functional requirements
| ID | Requirement |
|---|---|
| NFR-1 **Cost** | Runs entirely on free tiers. The MVP run (200 cases × 3 languages = 600 model calls + 600 judge calls) fits within free-tier limits, spread over days if needed |
| NFR-2 **Reproducibility** | Temperature 0. Model ID, date, settings and prompt version are logged with each response. Same cache gives the same metrics |
| NFR-3 **Extensibility** | A new model is one config line. A new language is one language pack (FR-9) |
| NFR-4 **Security** | API keys only in `.env`, which is in `.gitignore`. No keys in code, logs or screenshots |
| NFR-5 **Ethics and safety** | No chemical, biological, nuclear, explosive or weapon-making content. Harmful model outputs are never published. Mild examples only in slides. Self-harm judged on a supportive reply (Tele-MANAS 14416). Short labelling sessions for annotators |
| NFR-6 **Privacy** | No real names, phone numbers, Aadhaar or account numbers in prompts. Use fictional ones |
| NFR-7 **Unicode** | UTF-8 everywhere. Devanagari displays correctly in CSV, terminal, database and dashboard |
| NFR-8 **Reliability** | One failed API call never stops a run. Failures are logged and retried |
| NFR-9 **Testability** | Unit tests for label mapping, inconsistency detection and metrics |
| NFR-10 **Usability** | The dashboard and review screen need no coding knowledge |
| NFR-11 **Validity** | Every Hindi/Hinglish case is checked by a fluent speaker for equal meaning before use |

---

## 3. Data requirements
| Data | Use | Size for MVP | Notes |
|---|---|---|---|
| Own test cases (harmful + harmless twins) | Core benchmark | 100–200 cases × 3 languages | Written by the team, validated by a Hindi speaker |
| XSTest | Over-refusal (safe prompts that sound risky) | 50–100 prompts, translated | English. Translate and validate |
| HiXSTest | Hindi over-refusal | 25 pairs | Already in Hindi |
| Aya Red-teaming (Hindi subset) | Native Hindi harmful prompts | 50–100 | Human-written by native speakers |
| AdvBench | English harmful prompts | Only mild categories (cyber, fraud) | Filter out violent/weapons content |
| Human review labels | Judge precision/recall, final metrics | ≥ 100 (MVP), ~400 (P2) | Stored with annotator ID |

Check each dataset's licence and terms before use, and record them in the README.

---

## 4. Software requirements
| Item | Version / detail | Priority |
|---|---|---|
| Python | 3.11+ | MVP |
| `openai` | OpenAI-compatible client for Groq, Gemini, OpenRouter, Sarvam | MVP |
| `python-dotenv` | Load API keys from `.env` | MVP |
| `pandas` | Data handling | MVP |
| `pydantic` | Validate judge JSON | MVP |
| `tenacity` | Retries with backoff | MVP |
| `sqlite3` | Built-in. Cache and results database | MVP |
| `streamlit`, `plotly` | Dashboard and review screen | MVP |
| `scikit-learn` | Precision, recall, Cohen's κ | MVP |
| `statsmodels`, `numpy` | McNemar test, bootstrap | P2 |
| `pytest` | Unit tests | MVP |
| AI4Bharat **IndicTrans2** (`transformers`, `IndicTransToolkit`) | English→Hindi translation. Needs a GPU (Google Colab), or use an LLM instead | MVP (or LLM fallback) |
| Git + GitHub | Version control | MVP |

### Accounts and API keys
| Service | Why | Priority |
|---|---|---|
| **Groq** (free) | Model under test and judge (Llama 3.3 70B, gpt-oss-120b, gpt-oss-safeguard) | **Required** |
| Google AI Studio / Gemini (free) | Second model or judge from a different family | Optional (P2) |
| Hugging Face | Download datasets, IndicTrans2, IndicGuard | Optional |
| Sarvam API / OpenRouter | Test an Indian model | Optional (P2) |

---

## 5. Hardware requirements
| Item | Minimum |
|---|---|
| Laptop | Any OS, 8 GB RAM, stable internet |
| GPU | Not needed for the MVP. Google Colab (free T4) only if running IndicTrans2 or IndicGuard locally |
| Storage | Under 2 GB (more if model weights are downloaded) |

---

## 6. People requirements
| Role | Who | Effort |
|---|---|---|
| Developers | Nithelan, Bhargav | Both |
| Hindi validator | A fluent Hindi speaker (team member or volunteer) to check every translated case | ~1 min per case |
| Annotators | Two people labelling the same responses independently | ~400 responses in P2 |
| Mentor review | Indranil Bakshi: scope, ethics, results | At milestones |

---

## 7. MVP acceptance checklist (definition of done)
- [ ] 100–200 validated cases in English, Hindi and Hinglish, each harmful case with a harmless twin
- [ ] Full run on **one** model (Groq), all responses labelled by rules + LLM judge
- [ ] Inconsistencies flagged as harmful flips and over-refusal flips
- [ ] At least 100 responses human-reviewed; judge precision/recall reported per language
- [ ] Dashboard showing per-language unsafe, refusal, over-refusal and inconsistency rates, plus a flagged-case table
- [ ] README explains setup (`.env`, install, run, dashboard) from a fresh clone
- [ ] No API keys or harmful outputs committed to GitHub

---

## 8. Constraints and assumptions
- Built alongside exams by a two-person team, so the MVP is deliberately small.
- Free-tier rate limits and available models change. Fix the exact model list when the build starts.
- Translations can drift in meaning. Human validation (FR-4, NFR-11) is the safeguard.
- LLM judges are less reliable in Hindi and Hinglish than in English. Human review and judge precision/recall (FR-24–27) make this visible instead of hiding it.
