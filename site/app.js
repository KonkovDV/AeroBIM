(() => {
  "use strict";

  const I18N = {
    ru: {
      title: "AeroBIM — детерминированная проверка стыков проектной документации",
      desc: "Открытый инструмент сверки IFC, IDS 1.0, текстового слоя PDF, спецификаций и расчётных таблиц с fail-closed вердиктом.",
      skip: "Перейти к содержимому",
      navArch: "Архитектура",
      navHouse: "Кейс",
      navSim: "Симулятор",
      navKernel: "Ядро",
      navStart: "Запуск",
      navDeck: "Презентация",
      navScope: "Границы",
      navLic: "Лицензии",
      eyebrow: "openBIM · Python 3.12 · MIT",
      heroTitle: "Проверка стыков проектного комплекта без скрытых догадок",
      heroLead:
        "AeroBIM сверяет модели IFC, требования IDS 1.0, текстовый слой чертежей PDF, спецификации и объявленные расчётные таблицы. Каждая находка ведёт к источнику, а пропущенная проверка никогда не превращается в зелёный статус.",
      ctaRepo: "Репозиторий на GitHub",
      ctaDeck: "Презентация",
      ctaDemo: "Живой отчёт",
      ctaStart: "Быстрый старт",
      houseTitle: "Учебный дом из 6 файлов: как выглядит реальная проверка",
      houseLead: "Один прогон check_folder по Word, Excel, PDF и IFC находит 7 расхождений на стыках и честно выносит 1 неразобранный пункт на решение эксперта.",
      thHouseFile: "Файл",
      thHouseCheck: "Результат сверки",
      thHouseStatus: "Статус",
      hc1: "СТ-1: толщина 250 мм в ведомости против 200 мм в модели",
      hc2: "СТ-1: толщина 250 мм на листе против 200 мм в модели",
      hc3: "Помещение 102: 19,54 м² против 17,54 м² в модели",
      hc4: "ДГ-1: 4 шт. против 3 шт. (табл. 1, стр. 2, ст. 3)",
      hc5: "СТ-2: REI 60 < REI 90 · НС-1: 2,5 < 3,2 · ДГ-2: 800 < 900 мм",
      hc6: "«Ширина дверей на путях эвакуации в свету не менее 1,2 м»",
      stErr: "ошибка",
      stErr3: "3 ошибки",
      stCheck: "проверить",
      stMan: "человеку",
      btnErrRep: "Открыть отчёт с ошибками",
      btnOkRep: "Открыть исправленный дом",
      btnOpenDeck: "Смотреть презентацию (10 слайдов)",
      tabFolder: "Своя папка",
      ctaArch: "Архитектура",
      ctaDocs: "Документация",
      archTitle: "Четыре контура и владение вердиктом",
      archLead:
        "Языковые модели и OCR помогают с формулировками и разбором сканов, но не имеют доступа к вычислению summary.passed. При выключенной и включённой модели вердикт совпадает.",
      d1Title: "1. Приём данных",
      d2Title: "2. Детерминированное ядро",
      d3Title: "3. Доказательства",
      d4Title: "4. Ревью и экспорт",
      dAdvTitle: 'Советующий контур (origin="advisory"): LLM / VLM / OCR',
      dAdvSub: "Не пишет summary.passed · OFF == ON · расхождение штампа → ABSTAIN",
      dBlocked: "нет записи",
      simTitle: "Интерактивный симулятор исходов",
      simLead:
        "Попробуйте убрать таблицу возможностей или включить советующую LLM: порядок свёртки повторяет package_outcome.py сверху вниз. Отсутствие данных никогда не даёт pass.",
      simErrors: "Есть ошибка уровня error (или жёсткая коллизия)",
      simCapTable: "Таблица возможностей присутствует",
      simReqCap: "Статус обязательной проверки",
      simHitl: "Есть спорное чтение чертежа / штампа (HITL)",
      simRebar: "Подключён отчёт OpenRebar v2",
      simWarnings: "Есть предупреждения (warning)",
      simLlm: 'Советующая LLM (origin="advisory")',
      reasonFailed:
        "Найдена детерминированная ошибка уровня error (или жёсткая коллизия при активной политике) — пакет не проходит.",
      reasonNoTable:
        "Таблица возможностей отсутствует. На любом профиле отсутствие таблицы блокирует прохождение (BLOCKED).",
      reasonCapBlocked: (cap) =>
        `Обязательная проверка имеет статус ${cap}. Отсутствие или сбой проверки не превращаются в pass.`,
      reasonReviewRebar:
        "Подключён отчёт OpenRebar v2: итог ограничен уровнем REVIEW_REQUIRED до проверки инженером.",
      reasonReviewHitl:
        "Есть неоднозначное чтение чертежа или штампа: требуется решение эксперта.",
      reasonWarn:
        "Ошибок нет, все обязательные проверки OK, остались предупреждения.",
      reasonPass:
        "Ошибок и предупреждений нет, все обязательные проверки выполнены со статусом OK.",
      invPrefix: "Проверка OFF == ON:",
      invSame: "при выключенной и включённой LLM исход одинаковый",
      kernelTitle: "Восемь инженерных опор ядра",
      kernelLead:
        "Механизмы, на которых держатся воспроизводимость и защита от ложноположительных отчётов.",
      k1Title: "Единый вход для IFC",
      k1Body:
        "IFC2x3, IFC4 ADD2 и IFC4x3 открываются через одну точку входа со сверкой числа экземпляров SPF и дискового RocksDB (до 1,5 ГБ на жёстком профиле).",
      k2Title: "Офлайн-схемы IDS 1.0",
      k2Body:
        "IfcTester загружает базовые W3C XSD из локальных копий без сетевых обращений к www.w3.org. Поломка запрошенного набора правил валит проверку.",
      k3Title: "PDFium в дочернем процессе",
      k3Body:
        "Текстовый слой и кропы читаются изолированно с таймаутом и лимитом размера. Расхождение слоя PDF и OCR на штампе даёт ABSTAIN и requires_hitl=true.",
      k4Title: "Допуск ε и марки",
      k4Body:
        "Сравнение чисел идёт в Decimal без двоичных хвостов float. Омоглифы стали сворачиваются (С345 = C345, без латинской I), диапазоны стояков раскрываются.",
      k5Title: "Тройка расчётной сверки",
      k5Body:
        "Сверяется только полная совпадающая тройка element_id × section_id × parameter_id. MATCH подтверждает совпадение чисел в таблице, а не расчёт МКЭ.",
      k6Title: "Контракт обмена и BCF",
      k6Body:
        "Находка без finding_id и evidence_refs не выпускается. Отказ и уточнение требуют заметки; BCF 2.1 / 3.0 с подсветкой критичности проверяется по XSD (уровень T1).",
      k7Title: "CI/CD и квитанция доказательств",
      k7Body:
        "Замечания выгружаются в SARIF 2.1.0 с устойчивыми отпечатками, а пакет доказательств получает квитанцию in-toto Statement v1 для независимой перепроверки SHA-256.",
      k8Title: "Read-only MCP, объёмы и сдвиг",
      k8Body:
        "Локальный MCP-сервер работает строго на чтение с изоляцией арендаторов. Ведомость ITO считает суммы в Decimal, а конформный аудит публикует долю пустых множеств.",
      qsTitle: "Быстрый запуск",
      qsLead:
        "Командная строка требует только Python 3.12. Для браузерной оболочки дополнительно нужен Node 22.22.2+.",
      tabUi: "UI-оболочка",
      copy: "Копировать",
      copied: "Скопировано",
      scopeTitle: "Что подтверждено, а что вне рамок",
      scopeLead:
        "Репозиторий публикует только то, что воспроизводится локально и в CI. Метрики на реальных коммерческих проектах не заявляются.",
      thArea: "Область",
      thStatus: "Статус",
      thNote: "Комментарий",
      stOk: "В репозитории",
      stHold: "Не заявляется",
      stOut: "Вне охвата",
      s1Area: "IFC / IDS 1.0 / кросс-док проверки",
      s1Note: "Подтверждено автотестами на синтетических и открытых наборах",
      s2Area: "Изоляция советующего ИИ (OFF == ON)",
      s2Note: "Проверяется тестами инвариантности и prompt injection",
      s3Area: "Выгрузка BCF 2.1 / 3.0 (T1)",
      s3Note: "Структурный ZIP/XML; импорт в конкретную СОД (T2) — NOT_VERIFIED",
      s4Area: "Системные коллизии MEP",
      s4Note: "Нужна реальная федеративная модель с согласованной матрицей зазоров",
      s5Area: "Точность >90% и SLA ≤30 мин",
      s5Note: "Все числа в runtime-baseline-latest.json относятся к фикстурам",
      s6Area: "Нативные RVT, NWD, DWG, .lir",
      s6Note: "Отклоняются с явным отказом UNSUPPORTED_NATIVE_FORMAT",
      s7Area: "Независимый решатель МКЭ",
      s7Note: "Сравниваются только напечатанные значения в таблицах",
      licTitle: "Лицензии и безопасность сборки",
      licLead:
        "Код AeroBIM открыт под MIT. Сторонние библиотеки сохраняют собственные лицензии, а опциональный AGPL-компонент исключён из runtime-лока и Docker-образа.",
      thComp: "Компонент",
      thWhere: "Роль в поставке",
      l1Note: "Основной код репозитория",
      l2Note: "Разбор IFC и IDS за слоем адаптеров, без модификаций",
      l3Note: "Просмотр IFC в браузере (лимит WASM 256 МиБ)",
      l4Note: "Чтение PDF и рендер отчётов без AGPL",
      l5Note: "Опциональный extra; отсутствует в requirements-lock.txt и Docker",
      footerNote: "Самостоятельный open-source проект (MIT)",
      fBoundary: "Граница заявлений",
      fAudit: "Аудит RTA",
      fSec: "Безопасность",
    },
    en: {
      title: "AeroBIM — deterministic cross-file checks for construction packages",
      desc: "Open-source checker for IFC, IDS 1.0, PDF text layers, schedules, and declared calculation tables with fail-closed verdicts.",
      skip: "Skip to content",
      navArch: "Architecture",
      navHouse: "Case Study",
      navSim: "Simulator",
      navKernel: "Kernel",
      navStart: "Quick Start",
      navDeck: "Presentation",
      navScope: "Scope",
      navLic: "Licenses",
      eyebrow: "openBIM · Python 3.12 · MIT",
      heroTitle: "Cross-file design checks without silent passes",
      heroLead:
        "AeroBIM compares IFC models, IDS 1.0 requirements, PDF drawing text layers, schedules, and declared calculation tables. Every finding carries provenance, and missing checks never turn into a green verdict.",
      ctaRepo: "GitHub Repository",
      ctaDeck: "Presentation",
      ctaDemo: "Live Report",
      ctaStart: "Quick Start",
      houseTitle: "6-file training house: what a real check looks like",
      houseLead: "A single check_folder run across Word, Excel, PDF, and IFC catches 7 seam mismatches and leaves 1 unparsed clause for human review.",
      thHouseFile: "File",
      thHouseCheck: "Comparison result",
      thHouseStatus: "Status",
      hc1: "ST-1: 250 mm in schedule vs. 200 mm in model",
      hc2: "ST-1: 250 mm on sheet AR-5 vs. 200 mm in model",
      hc3: "Room 102: 19.54 m² vs. 17.54 m² in model",
      hc4: "DG-1: 4 pcs vs. 3 pcs (table 1, row 2, col 3)",
      hc5: "ST-2: REI 60 < REI 90 · NS-1: 2.5 < 3.2 · DG-2: 800 < 900 mm",
      hc6: "Clear door width along escape routes at least 1.2 m",
      stErr: "error",
      stErr3: "3 errors",
      stCheck: "review",
      stMan: "human",
      btnErrRep: "Open report with errors",
      btnOkRep: "Open clean house report",
      btnOpenDeck: "View presentation (10 slides)",
      tabFolder: "Your folder",
      ctaArch: "Architecture",
      ctaDocs: "Documentation",
      archTitle: "Four contours and verdict ownership",
      archLead:
        "Language models and OCR may draft wording or assist with scans, yet they cannot touch summary.passed. Turning advisory models off or on produces the exact same outcome.",
      d1Title: "1. Ingest",
      d2Title: "2. Deterministic core",
      d3Title: "3. Evidence",
      d4Title: "4. Review & export",
      dAdvTitle: 'Advisory contour (origin="advisory"): LLM / VLM / OCR',
      dAdvSub: "Cannot write summary.passed · OFF == ON · stamp mismatch → ABSTAIN",
      dBlocked: "no write path",
      simTitle: "Interactive outcome simulator",
      simLead:
        "Drop the capability table or toggle the advisory LLM. Evaluation mirrors package_outcome.py top to bottom: missing evidence never passes.",
      simErrors: "Error-level finding (or hard clash under policy)",
      simCapTable: "Capability table present",
      simReqCap: "Required capability status",
      simHitl: "Unresolved drawing / stamp read (HITL)",
      simRebar: "OpenRebar v2 report attached",
      simWarnings: "Warnings present",
      simLlm: 'Advisory LLM (origin="advisory")',
      reasonFailed:
        "A deterministic error-level finding (or active hard clash) triggers FAILED.",
      reasonNoTable:
        "Capability table is missing. Every profile treats absent capabilities as BLOCKED.",
      reasonCapBlocked: (cap) =>
        `Required capability status is ${cap}. Missing or failing checks never pass.`,
      reasonReviewRebar:
        "OpenRebar v2 reports cap the outcome at REVIEW_REQUIRED until an engineer reviews.",
      reasonReviewHitl:
        "An ambiguous drawing or stamp read is waiting for human review.",
      reasonWarn:
        "Zero errors, all required capabilities are OK, warnings remain.",
      reasonPass:
        "Zero errors, zero warnings, and every required capability is OK.",
      invPrefix: "OFF == ON check:",
      invSame: "identical outcome with advisory LLM off and on",
      kernelTitle: "Eight engineering pillars",
      kernelLead:
        "Mechanisms that keep runs reproducible and prevent false green reports.",
      k1Title: "Single IFC entry point",
      k1Body:
        "IFC2x3, IFC4 ADD2, and IFC4x3 open through one entry point with SPF-vs-RocksDB entity count reconciliation (up to 1.5 GB on the hard profile).",
      k2Title: "Offline IDS 1.0 schemas",
      k2Body:
        "IfcTester resolves base W3C XSD schemas from local files with zero network requests to www.w3.org. A broken requested rule set fails the check.",
      k3Title: "Child-process PDFium",
      k3Body:
        "Text layers and crops run in an isolated child process with timeout and size caps. Vector PDF vs. OCR disagreement on stamps returns ABSTAIN and requires_hitl=true.",
      k4Title: "Decimal ε & marks",
      k4Body:
        "Numeric comparisons use Decimal to eliminate float tails. Steel homoglyphs fold (С345 = C345, Latin I never folds), and riser ranges expand cleanly.",
      k5Title: "Calculation triple",
      k5Body:
        "Only a complete matching element_id × section_id × parameter_id triple is citable. MATCH verifies printed table numbers, never an FEA solver run.",
      k6Title: "Exchange contract & BCF",
      k6Body:
        "Findings without finding_id and evidence_refs are refused. Reject and clarify require a note; BCF 2.1 / 3.0 with severity coloring validates against XSD (level T1).",
      k7Title: "CI/CD & evidence receipt",
      k7Body:
        "Findings export as SARIF 2.1.0 with stable fingerprints, and evidence bundles ship an in-toto Statement v1 receipt for offline SHA-256 re-verification.",
      k8Title: "Read-only MCP, ITO & shift audit",
      k8Body:
        "A local stdio MCP server exposes read-only tenant-scoped tools. Decimal ITO tracks property completeness, and conformal audit reports empty-set shift rates.",
      qsTitle: "Quick start",
      qsLead:
        "The headless CLI needs only Python 3.12. The browser review shell adds Node 22.22.2+.",
      tabUi: "Review UI",
      copy: "Copy",
      copied: "Copied",
      scopeTitle: "Verified vs. out of scope",
      scopeLead:
        "This repository publishes only what reproduces locally and in CI. No real-project accuracy or SLA claims are made.",
      thArea: "Area",
      thStatus: "Status",
      thNote: "Notes",
      stOk: "In repository",
      stHold: "Not claimed",
      stOut: "Out of scope",
      s1Area: "IFC / IDS 1.0 / cross-doc checks",
      s1Note: "Verified by automated tests on synthetic and open fixtures",
      s2Area: "Advisory AI isolation (OFF == ON)",
      s2Note: "Covered by invariance and prompt-injection regression tests",
      s3Area: "BCF 2.1 / 3.0 export (T1)",
      s3Note: "Structural ZIP/XML only; target CDE import (T2) is NOT_VERIFIED",
      s4Area: "Federated MEP system clash",
      s4Note: "Requires a real coordinated MEP model and signed clearance matrix",
      s5Area: "Real-project >90% accuracy & ≤30 min SLA",
      s5Note: "All metrics in runtime-baseline-latest.json come from fixtures",
      s6Area: "Native RVT, NWD, DWG, .lir",
      s6Note: "Rejected explicitly with UNSUPPORTED_NATIVE_FORMAT",
      s7Area: "Independent FEA / structural solver",
      s7Note: "Compares declared printed table values only",
      licTitle: "Licensing and build security",
      licLead:
        "AeroBIM source code is MIT-licensed. Third-party dependencies keep their own licenses, and optional AGPL PyMuPDF stays out of the runtime lockfile and Docker image.",
      thComp: "Component",
      thWhere: "Role in distribution",
      l1Note: "Core repository source code",
      l2Note: "IFC and IDS parsing behind adapters, unmodified",
      l3Note: "In-browser IFC viewer (256 MiB WASM cap)",
      l4Note: "PDF reading and report rendering without AGPL",
      l5Note: "Optional extra; excluded from requirements-lock.txt and Docker",
      footerNote: "Standalone open-source project (MIT)",
      fBoundary: "Claim boundary",
      fAudit: "RTA audit",
      fSec: "Security",
    },
  };

  const SNIPPETS = {
    win: `git clone https://github.com/KonkovDV/AeroBIM.git
cd AeroBIM\\backend
py -3.12 -m venv .venv
.\\.venv\\Scripts\\python.exe -m pip install -e ".[dev,raster]"
.\\.venv\\Scripts\\python.exe -m aerobim.tools.run_demo_ifc_acceptance_gate`,
    unix: `git clone https://github.com/KonkovDV/AeroBIM.git
cd AeroBIM/backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,raster]"
python -m aerobim.tools.run_demo_ifc_acceptance_gate`,
    ui: `# From repository root (requires backend/.venv and Node 22.22.2+)
# Linux / macOS:
./start.sh

# Windows PowerShell (keep the leading .\\):
.\\start.bat

# UI: http://127.0.0.1:5173   API: http://127.0.0.1:8080`,
    api: `GET  /health
GET  /ready
GET  /v1/system/capabilities
POST /v1/uploads
POST /v1/analyze/project-package
POST /v1/analyze/project-package/submit
GET  /v1/reports/{id}/coverage
GET  /v1/reports/{id}/revision-diff
GET  /v1/reports/{id}/export/{json,html,pdf,sarif,bcf,bundle}
POST /v1/reports/{id}/review-events`,
    tools: `# Run from AeroBIM/backend inside .venv
python -m aerobim.tools.export_sarif --report-id <id> --out findings.sarif.json
python -m aerobim.tools.export_information_takeoff --ifc ../samples/ifc/wall-pset-qto-pass.ifc --format csv
python -m aerobim.tools.mcp_server --storage-dir var/reports --tenant-id acme
python -m aerobim.tools.check_release_agreement_gate --agreement-json agreement.json
python -m aerobim.tools.verify_evidence_bundle --bundle ../artifacts/evidence-bundle/demo`,
    folder: `# First launch on the 6-file training house (no Redis, no Docker):
./run-demo.sh          # Linux / macOS
.\\run-demo.bat         # Windows PowerShell

# Check any project folder with Word, Excel, PDF, and IFC:
python -m aerobim.tools.check_folder "path/to/folder" --pdf --sarif --open`,
  };

  const qs = (sel) => document.querySelector(sel);
  const qsa = (sel) => Array.from(document.querySelectorAll(sel));

  function initialLang() {
    const fromUrl = new URLSearchParams(window.location.search).get("lang");
    if (fromUrl === "ru" || fromUrl === "en") return fromUrl;
    const saved = localStorage.getItem("aerobim_lang");
    if (saved === "ru" || saved === "en") return saved;
    return navigator.language && navigator.language.toLowerCase().startsWith("ru") ? "ru" : "en";
  }

  let lang = initialLang();
  let activeTab = "win";

  function applyLang(next) {
    lang = next === "en" ? "en" : "ru";
    localStorage.setItem("aerobim_lang", lang);
    document.documentElement.lang = lang;
    const dict = I18N[lang];
    document.title = dict.title;
    const metaDesc = qs('meta[name="description"]');
    if (metaDesc) metaDesc.setAttribute("content", dict.desc);
    const toggle = qs("#lang-toggle");
    if (toggle) toggle.textContent = lang === "ru" ? "EN" : "RU";
    qsa("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      if (key && typeof dict[key] === "string") {
        el.textContent = dict[key];
      }
    });
    updateSimulator();
  }

  function applyTheme(next) {
    const theme = next === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("aerobim_theme", theme);
    const btn = qs("#theme-toggle");
    if (btn) btn.textContent = theme === "dark" ? "☾" : "☀";
  }

  function initTheme() {
    const saved = localStorage.getItem("aerobim_theme");
    if (saved === "dark" || saved === "light") {
      applyTheme(saved);
      return;
    }
    const prefersDark =
      window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    applyTheme(prefersDark ? "dark" : "light");
  }

  function computeOutcome(state) {
    if (state.errors) return { outcome: "failed", passed: false, reasonKey: "reasonFailed" };
    if (!state.capTable) return { outcome: "blocked", passed: false, reasonKey: "reasonNoTable" };
    if (state.reqCap !== "OK") {
      return { outcome: "blocked", passed: false, reasonKey: "reasonCapBlocked" };
    }
    if (state.rebarV2) {
      return { outcome: "review_required", passed: false, reasonKey: "reasonReviewRebar" };
    }
    if (state.hitl) {
      return { outcome: "review_required", passed: false, reasonKey: "reasonReviewHitl" };
    }
    if (state.warnings) {
      return { outcome: "pass_with_warnings", passed: true, reasonKey: "reasonWarn" };
    }
    return { outcome: "pass", passed: true, reasonKey: "reasonPass" };
  }

  function updateSimulator() {
    const dict = I18N[lang];
    const reqCap = qs("#sim-req-cap").value;
    const llmOn = qs("#sim-llm").checked;
    const result = computeOutcome({
      errors: qs("#sim-errors").checked,
      capTable: qs("#sim-cap-table").checked,
      reqCap,
      hitl: qs("#sim-hitl").checked,
      rebarV2: qs("#sim-rebar").checked,
      warnings: qs("#sim-warnings").checked,
    });

    const badge = qs("#sim-badge");
    badge.textContent = result.outcome;
    badge.className = `outcome-badge outcome-${result.outcome}`;
    qs("#sim-outcome").textContent = result.outcome;
    qs("#sim-passed").textContent = String(result.passed);
    qs("#sim-adv-readout").textContent = llmOn ? "ON" : "OFF";
    qs("#sim-llm-state").textContent = llmOn ? "ON" : "OFF";
    qs("#sim-reason").textContent =
      result.reasonKey === "reasonCapBlocked"
        ? dict.reasonCapBlocked(reqCap)
        : dict[result.reasonKey];
    qs("#sim-invariance").textContent = `${dict.invPrefix} ${result.outcome} == ${result.outcome} (${dict.invSame})`;
  }

  function renderTab(tab) {
    activeTab = tab;
    qsa(".tab-btn").forEach((btn) => {
      btn.setAttribute("aria-selected", String(btn.getAttribute("data-tab") === tab));
    });
    qs("#qs-code").textContent = SNIPPETS[tab];
  }

  initTheme();
  applyLang(lang);
  renderTab(activeTab);

  qs("#lang-toggle").addEventListener("click", () => {
    applyLang(lang === "ru" ? "en" : "ru");
  });
  qs("#theme-toggle").addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme");
    applyTheme(cur === "dark" ? "light" : "dark");
  });

  ["#sim-errors", "#sim-cap-table", "#sim-req-cap", "#sim-hitl", "#sim-rebar", "#sim-warnings", "#sim-llm"].forEach(
    (sel) => qs(sel).addEventListener("change", updateSimulator),
  );

  qsa(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => renderTab(btn.getAttribute("data-tab")));
  });

  qs("#copy-cmd").addEventListener("click", async () => {
    const text = SNIPPETS[activeTab];
    const btn = qs("#copy-cmd");
    const status = qs("#copy-status");
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const area = document.createElement("textarea");
      area.value = text;
      document.body.appendChild(area);
      area.select();
      document.execCommand("copy");
      area.remove();
    }
    btn.textContent = I18N[lang].copied;
    status.textContent = I18N[lang].copied;
    window.setTimeout(() => {
      btn.textContent = I18N[lang].copy;
      status.textContent = "";
    }, 1500);
  });
})();
