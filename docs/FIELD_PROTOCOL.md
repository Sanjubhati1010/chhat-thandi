# फील्ड माप प्रोटोकॉल — छत ठंडी (Printable Field Measurement Protocol)

> **गोपनीयता और डेटा नियम:** किसी भी घर का नाम, पूरा पता, फोन नंबर या चेहरे की फोटो **कभी रिकॉर्ड न करें**। केवल रैंडम कोड (`site_id`, जैसे `JPR-01`) और **2 दशमलव स्थान तक** अक्षांश/देशांतर (`lat_2dp`, `lon_2dp`) लिखें। केवल सामूहिक (aggregated) परिणाम ही साझा किए जा सकते हैं; व्यक्तिगत साइट CSV फाइलें `data/field/` में निजी रखी जाती हैं।

---

## भाग 1: हिंदी प्रोटोकॉल (प्रिंट करने योग्य / घरों के लिए मुख्य प्रति)

### 1. आवश्यक उपकरण (Equipment)
- नॉन-कॉन्टैक्ट **इन्फ्रारेड (IR) थर्मामीटर** (दूरी ~30 सेमी से मापने हेतु)
- **मैट ब्लैक इलेक्ट्रिकल टेप** (काला बिना चमक वाला टेप — उत्सर्जकता संदर्भ / reference patch के लिए)
- **मापने का फीता / स्केल** (30 सेमी दूरी व परत की मोटाई नोट करने हेतु)
- **डिजिटल हवा व नमी थर्मामीटर** (कमरे के अंदर व बाहर छांव की हवा के तापमान के लिए)
- **प्रिंट किया हुआ रिकॉर्ड फॉर्म / पेंसिल** और जीपीएस (केवल **2 दशमलव** तक `lat_2dp`, `lon_2dp`)

### 2. सुरक्षा और सहमति नियम (Safety & Consent Rules — अनिवार्य)
1. **अकेले कभी न जाएं:** फील्ड विजिट कम से कम **2 लोगों** के साथ करें।
2. **कमजोर छतों पर कभी न चढ़ें:** **टिन (`tin`), फाइबर/सीमेंट शीट (`fibre`), या फूस (`thatch`) की छत पर कभी पैर न रखें।** ऐसी छतों का माप सुरक्षित सीढ़ी, पक्की मुंडेर (parapet) या नीचे छांव से ही लें; यदि सुरक्षित न हो तो सतह माप छोड़ दें।
3. **मकान मालिक की स्पष्ट सहमति (Consent):** माप शुरू करने से पहले घर के मालिक को स्पष्ट बताएं कि यह केवल छात्र/शोध कार्य है, कोई नाम/पता नहीं लिखा जा रहा, और वे किसी भी समय मना कर सकते हैं।
4. **कोई निजी पहचान नहीं:** किसी व्यक्ति का नाम, मकान नंबर, गली का पता, फोन नंबर या चेहरे वाली फोटो नोट्स में न लिखें।

### 3. माप का समय (Measuring Times)
एक ही दिन में नीचे दिए गए **5 निश्चित समयों** (स्थानीय समय) पर माप लें:
- **09:00**, **11:00**, **13:00**, **15:00**, **17:00** (`9, 11, 13, 15, 17 h`)

### 4. छत की बाहरी सतह का माप (5 बिंदु + काला टेप संदर्भ)
> **चेतावनी (IR थर्मामीटर त्रुटि):** IR थर्मामीटर **चमकदार (टिन/एल्यूमिनियम) या सफेद पेंट की हुई सतहों का तापमान कई °C गलत पढ़ सकता है**। इसलिए नीचे दिया गया **मैट ब्लैक टेप पैच ही आपका विश्वसनीय संदर्भ (reference)** है।

1. **काला टेप पैच (`tape_patch_C`):** छत के खुले हिस्से (छाया से दूर) पर मैट ब्लैक टेप का एक छोटा टुकड़ा (कम से कम 5×5 सेमी) चिपकाएं और कम से कम **5 मिनट** सतह के साथ तापमान बराबर होने दें। IR थर्मामीटर को टेप से **30 सेमी** ऊपर रखकर तापमान रिकॉर्ड करें।
2. **5 छत सतह बिंदु (`surface_median_C`):** छत के बीच और चारों दिशाओं में फैले **5 अलग-अलग बिंदुओं** पर (सीधी धूप वाले खुले हिस्से में, पानी या छाया से दूर) IR गन को सतह से **30 सेमी** दूर रखकर रीडिंग लें। इन 5 रीडिंग का **माध्यिका (median)** `surface_median_C` कॉलम में लिखें।
3. यदि `surface_median_C` और `tape_patch_C` में `3 °C` से अधिक का अंतर आए, तो दोनों को बिल्कुल ज्यों का त्यों दर्ज करें और `notes` में सतह की चमक/रंग लिखें (कोई डेटा हटाएं नहीं)।

### 5. भीतरी छत, हवा, मौसम और परत विवरण
- **भीतरी छत (`ceiling_median_C`):** उसी छत के ठीक नीचे कमरे के अंदर छत की भीतरी सतह के **3 बिंदुओं** पर माप लें और उनका **माध्यिका (median)** लिखें।
- **कमरे की हवा (`room_air_C`):** कमरे के बीच, दीवारों व पंखे/कूलर की सीधी हवा से दूर हवा का तापमान दर्ज करें, तथा कूलिंग स्थिति (`fan / cooler / AC / none`) लिखें।
- **बाहरी छांव की हवा (`shade_air_C`):** छत के स्तर या आंगन में सीधी धूप से दूर छांव में हवा का तापमान नोट करें।
- **आकाश व हवा स्थिति:** `sky` (`clear / part / cloud`) और `wind_estimate` (`calm / light / breeze`) दर्ज करें।
- **छत और परत की मोटाई (`layer_thickness_notes`):** छत का प्रकार (`RCC flat / tin / thatch / sloping`), ऊपरी परत (`top_layer`), रंग (`colour`), कोटिंग की उम्र (`age_years`) और मापी/अनुमानित परत मोटाई (जैसे `RCC 150 mm, white paint`, `XPS 50 mm + white coat`, या `unknown`) स्पष्ट लिखें।
- **स्थान (`lat_2dp`, `lon_2dp`):** केवल **2 दशमलव अंक** तक (जैसे `26.91`, `75.79`)।

---

## Part 2: English Copy (Printable Field Measurement Protocol)

> **Privacy & Data Rule:** **NEVER record names, street addresses, phone numbers, or photos of faces.** Record only an anonymous random code (`site_id`, e.g., `JPR-01`) and coordinates rounded to **2 decimal places only** (`lat_2dp`, `lon_2dp`). Raw site files remain private in gitignored `data/field/`; **only aggregated results may be shared**.

### 1. Equipment
- Non-contact **Infrared (IR) thermometer** (held at **30 cm** target distance)
- **Matte black electrical tape** (high-emissivity reference patch, $\varepsilon \approx 0.95$)
- **Measuring tape / ruler** (to keep 30 cm distance & note visible layer thicknesses)
- **Digital air thermo-hygrometer** (for indoor `room_air_C` and outdoor `shade_air_C`)
- Printed sheet or CSV entry device + GPS rounded strictly to **2 decimal places**

### 2. Safety & Consent Rules (Mandatory)
1. **Never work alone:** Conduct field visits in teams of at least **two people**.
2. **Never climb on weak roofs:** **Do NOT step or climb onto `tin`, `fibre` (cement/FRP sheet), or `thatch` roofs.** Take IR readings only from a safe ladder edge, solid parapet, or shaded access; skip surface contact if unsafe.
3. **Owner consent first:** Obtain clear verbal consent explaining that participation is voluntary, anonymous, and for a student research prototype.
4. **Zero PII:** Record zero names, zero house/street addresses, zero phone numbers, and no identifying photos.

### 3. Measuring Schedule
Record readings on the same day at **5 scheduled local hours**:
- **09:00**, **11:00**, **13:00**, **15:00**, **17:00** (`9, 11, 13, 15, 17 h`)

### 4. Outer Roof Surface Measurements (5 Points + Black-Tape Reference)
> **Warning (IR Thermometer Accuracy):** Handheld IR thermometers can misread **shiny (tin/metal) or white-coated surfaces by several °C** due to low/uncertain emissivity and sky reflection. **The matte black tape patch (`tape_patch_C`) is the emissivity reference.**

1. **Black-tape reference patch (`tape_patch_C`):** Stick a ~5×5 cm strip of matte black electrical tape flat onto the sunlit test surface, wait **5 minutes** for thermal equilibrium, and read at **30 cm** distance.
2. **5 surface points (`surface_median_C`):** Measure **5 well-spaced points** across the sunlit roof area from **30 cm** perpendicular distance, and record the **median** as `surface_median_C`.
3. Never alter or discard readings that diverge from the tape patch; `scripts/field_compare.py` flags `|surface_median_C - tape_patch_C| > 3 °C` separately.

### 5. Ceiling, Air Temperatures, Sky/Wind & Layer Notes
- **Ceiling surface (`ceiling_median_C`):** Measure **3 points** on the underside ceiling directly beneath the tested roof area and record the median.
- **Room & shade air (`room_air_C`, `shade_air_C`):** Measure indoor air away from walls/direct fan jets, outdoor air in ventilated shade, and note `cooling_in_room` (`fan` / `cooler` / `AC` / `none`).
- **Sky & wind:** Record `sky` (`clear` / `part` / `cloud`) and `wind_estimate` (`calm` / `light` / `breeze`).
- **Structure & layer thickness:** Record `roof_type`, `top_layer`, `colour`, `age_years`, and `layer_thickness_notes` (e.g., `RCC 150 mm`, `XPS 50 mm + white paint`, or `unknown`).
- **Coordinates:** Truncate/round `lat_2dp` and `lon_2dp` strictly to **2 decimal places** (~1.1 km resolution).
