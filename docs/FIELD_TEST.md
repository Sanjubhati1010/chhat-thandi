# Jaipur Field Test Guide (`Chhat Thandi`)

Guide for testing **Chhat Thandi** with **3 to 5 real homes in Jaipur** and logging observations in [`docs/field_test_template.csv`](field_test_template.csv).

---

## Privacy Rule (Mandatory)

**Do NOT store names, addresses, phone numbers, house number plates, or faces anywhere** — not in the CSV, not in handwritten notes, and not in roof photos.

- Always use anonymous IDs (`HOME-01`, `HOME-02`, ...).
- Before taking a roof photo, check the frame carefully so no people, faces, neighbours' roofs with people, or personal documents appear.
- If you save test photos temporarily for offline checks, place them only inside `photos_test/` (gitignored) and delete them once done.

---

## Hindi Consent Script (Read Out Loud Before Starting)

> "नमस्ते, मैं एक छात्र प्रोजेक्ट (**छत ठंडी**) पर काम कर रहा/रही हूँ। यह टूल घर की छत को गर्मी से ठंडा रखने के कम लागत वाले तरीकों के बारे में सरल हिंदी में जानकारी और मोटा अनुमान दिखाता है — यह किसी इंजीनियर की सलाह का विकल्प नहीं है।
>
> हम आपकी छत के आकार, बजट और बिजली बिल की जानकारी डालकर देखेंगे कि टूल की सलाह आपको कितनी साफ और उपयोगी लगती है।
>
> अगर आप छत की एक फोटो लेने की अनुमति दें, तो वह फोटो विश्लेषण के लिए **गूगल की Gemini AI सेवा** को भेजी जाएगी, ताकि फोटो से सिर्फ छत का प्रकार, रंग और दिखने वाली स्थिति समझी जा सके। फोटो में किसी व्यक्ति का चेहरा या निजी जानकारी नहीं ली जाएगी।
>
> हम **आपका नाम, पता, फोन नंबर या चेहरा कहीं भी रिकॉर्ड या सेव नहीं करेंगे** — सिर्फ एक कोड (`HOME-01`) लिखेंगे। आप फोटो देने या किसी भी सवाल का जवाब देने से **मना कर सकते हैं**, और चाहें तो **कभी भी इस जांच को रोक सकते हैं**। क्या हम आगे बढ़ सकते हैं?"

Proceed only if the homeowner clearly agrees. If they decline the photo, set `photo_taken` to `no` and continue with manual inputs only.

---

## 10-Minute Step-by-Step Procedure

1. **Minutes 0–2 — Consent & Roof Inspection:**
   - Read the Hindi consent script out loud and confirm consent.
   - Note roof type (`RCC flat`, `sloping`, `tin`, `thatch`), approximate area in sqft, whether the roof surface is dark/black (`yes`/`no`), and whether any insulation is already installed (`yes`/`no`/`unknown`).
   - Only if the homeowner agrees to a photo, take 1 clear photo of the roof surface (no faces, no house numbers, no documents).
2. **Minutes 2–4 — Bills, Tariff & Cooling Appliance:**
   - Ask whether the room below uses `fan`, `cooler`, or `ac`.
   - Check a recent electricity bill with the homeowner (do not photograph the bill) to read `tariff_rs_per_kwh`, `monthly_bill_summer_rs`, and `monthly_bill_winter_rs`.
   - Ask the homeowner to rate how hot the roof/room gets in summer (`1` = mild, `5` = unbearable).
3. **Minutes 4–7 — Run the Tool Together:**
   - Enter the inputs in Chhat Thandi (use the summer bill in `मासिक बिजली बिल` during the live run, and optionally upload the roof photo).
   - Read through the **विकल्पों की तुलना** table, the Hindi explanation, and **all safety warnings** (including structural checks for heavy options on tin/thatch, fire risk for thatch, and rainy/winter painting limits) together with the homeowner.
   - Record `photo_description_by_tool` and `options_shown_by_tool` (main options + any collapsed heavy-option warnings).
4. **Minutes 7–9 — Feedback & Local Price Reality:**
   - Ask the homeowner to rate how clear and understandable the Hindi advice was (`1` = confusing, `5` = very clear).
   - Ask which option (if any) they would actually consider (`owner_would_do`), and what feels wrong, missing, or impractical (`tool_mistakes_noticed`, `owner_comments`).
   - Record real Jaipur local painter/contractor quotes per sqft (`local_quote_paint_rs_per_sqft` and `local_quote_mud_phuska_rs_per_sqft`) from the homeowner's recent experience or a local contractor check.
5. **Minutes 9–10 — Wrap-Up & Privacy Check:**
   - Thank the homeowner and remind them that the tool's figures are **estimates**, not contractor quotes or structural engineering clearance.
   - Double-check your CSV row to confirm no name, address, phone number, or face was recorded anywhere.

---

## What to Record in `docs/field_test_template.csv`

Copy [`docs/field_test_template.csv`](field_test_template.csv) before logging visits (e.g. keep a local un-committed working sheet or fill rows with anonymous IDs only):

| Column | Expected format / notes |
|---|---|
| `home_id` | Anonymous ID only: `HOME-01` .. `HOME-05` |
| `date` | `YYYY-MM-DD` |
| `roof_type` | `RCC flat`, `sloping`, `tin`, or `thatch` |
| `roof_area_sqft` | Number (approximate area in sqft) |
| `roof_is_dark` | `yes` or `no` |
| `insulated` | `yes`, `no`, or `unknown` |
| `cooling_type` | `fan`, `cooler`, or `ac` |
| `monthly_bill_summer_rs` | Typical summer monthly electricity bill (₹) |
| `monthly_bill_winter_rs` | Typical winter monthly electricity bill (₹) |
| `tariff_rs_per_kwh` | Rate from electricity bill (₹/kWh) |
| `photo_taken` | `yes` or `no` |
| `photo_description_by_tool` | Output of `describe_roof_photo` (or `none` / error / `is_roof=False`) |
| `options_shown_by_tool` | Top options shown and their budget status (`बजट में` / `बजट में आ सकता है` / `बजट से अधिक` / heavy warning) |
| `owner_says_roof_gets_hot` | `1` to `5` (`1` = least hot, `5` = extremely hot) |
| `owner_found_advice_clear` | `1` to `5` (`1` = unclear, `5` = very clear Hindi) |
| `owner_would_do` | Which option ID/name the owner would choose, or `none` |
| `local_quote_paint_rs_per_sqft` | Real local Jaipur cool-roof paint quote in ₹/sqft (material + labour, or `unknown`) |
| `local_quote_mud_phuska_rs_per_sqft` | Real local Jaipur mud phuska quote in ₹/sqft (or `unknown`) |
| `tool_mistakes_noticed` | Any mismatch in photo check, language, cost realism, bill sanity warning, or safety advice |
| `owner_comments` | Homeowner's own reaction in brief (no personal details) |

---

## How to Compare with the Tool's Break-Even Rate

For **AC homes** (`cooling_type = ac`), the tool calculates a **break-even cost per sqft range** (`₹X` to `₹Y` per sqft, labelled *अनुमान / estimate*) for `cool_roof_paint`:

- **Below `₹X/sqft`:** At the local quote, cool roof paint is likely to pay back its cost in AC electricity savings within its 3–5 year lifespan (assuming Hyderabad study conditions hold).
- **Between `₹X` and `₹Y/sqft`:** Payback within the 3–5 year lifespan is uncertain and depends on actual roof shading, AC usage hours, and coating durability.
- **Above `₹Y/sqft`:** Unlikely to pay back through AC electricity savings alone within 3–5 years.

**Comparison steps during/after the field test:**
1. Record the real Jaipur market quote in `local_quote_paint_rs_per_sqft` (ask whether the quote includes surface cleaning/primer and 2 coats).
2. Compare `local_quote_paint_rs_per_sqft` against the tool's `₹X`–`₹Y` break-even range (note that the NDMA handbook only gives an upper bound `< Rs 100/sqft`, so local Jaipur quotes may be noticeably lower).
3. Record in `tool_mistakes_noticed` / `owner_comments` **whether the tool's advice agrees** with reality:
   - Did the tool's payback/break-even message match whether the local quote looks worthwhile to the owner?
   - If the tool showed `बजट में आ सकता है` because of the handbook's ₹100/sqft upper limit, would the real local quote actually fit the owner's stated budget?
4. For **`fan` or `cooler` homes**, the tool intentionally shows **no rupee saving or break-even rate** (because the LBNL/IIIT data comes from AC buildings). For these homes, compare `local_quote_paint_rs_per_sqft` and `local_quote_mud_phuska_rs_per_sqft` only against the homeowner's budget and comfort expectations, and note whether the owner still finds the options affordable.
