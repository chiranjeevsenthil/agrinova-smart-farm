"""
AgriNova - Intelligent Agronomy Chatbot Engine
Provides:
  1. Live Farm Telemetry Awareness (SQLite soil moisture, alerts, detections, camera status)
  2. Full lookup across all 38 Disease classes & Pest IPM guides from ai_engine
  3. Rich Agronomy Playbooks (Nutrition/NPK, Deficiencies, Irrigation, Soil pH, Bio-inputs, Weather, Nursery)
  4. Smart contextual follow-up suggestions
100% local, fast, zero paid API keys required.
"""

import html
import re
import db
from ai_engine import DISEASE_KNOWLEDGE, PEST_KNOWLEDGE


AGRONOMY_PLAYBOOKS = [
    {
        "id": "irrigation_drip",
        "title": "Irrigation & Drip Scheduling",
        "keywords": ["drip", "irrigate", "irrigation", "schedule", "how often water", "when to water", "watering", "overwater", "underwater", "wilt"],
        "reply": (
            "💧 <strong>Smart Irrigation & Drip Schedule:</strong><br>"
            "• <strong>Target Moisture Band:</strong> Keep root-zone moisture at <strong>45%–65%</strong> for most vegetables (Tomato, Pepper, Squash) and <strong>50%–70%</strong> for leafy greens.<br>"
            "• <strong>Best Time:</strong> Water early morning (<strong>6:00–9:00 AM</strong>) at the soil base so leaves dry quickly before nightfall, cutting fungal blight risk by over 50%.<br>"
            "• <strong>Deep Soak vs Light Sprinkle:</strong> Irrigate deeply every 2–3 days (when AgriNova drops near your threshold) rather than shallow daily misting, which keeps roots weak near the surface.<br>"
            "• <strong>Overwatering Signs (&gt;80%):</strong> Lower leaves yellowing &amp; drooping softly; risk of <em>Pythium</em> root rot. Pause watering and check drainage."
        ),
        "followups": ["What is my live soil moisture?", "How do I calibrate my soil sensor?", "Blossom end rot calcium fix"]
    },
    {
        "id": "nutrient_deficiency",
        "title": "Leaf Nutrient Deficiency Diagnostics",
        "keywords": ["deficiency", "yellow leaf", "yellow leaves", "purple leaf", "purple leaves", "chlorosis", "blossom end rot", "calcium", "magnesium", "iron", "nitrogen", "phosphorus", "potassium", "nutrient", "npk", "fertilizer", "fertilize"],
        "reply": (
            "🧪 <strong>Soil Nutrient &amp; Leaf Deficiency Guide:</strong><br>"
            "• <strong>Nitrogen (N) Deficiency:</strong> Uniform pale-yellowing of <em>older lower leaves</em> and thin stems. Fix: Compost, vermicompost tea, or balanced nitrogen feed.<br>"
            "• <strong>Phosphorus (P) Deficiency:</strong> Purplish-red tint on leaf undersides and slow root/flower start. Fix: Bone meal or rock phosphate + bio-fertilizer.<br>"
            "• <strong>Potassium (K) Deficiency:</strong> Scorched/brown crispy edges on mature leaves and weak disease immunity. Fix: Wood ash, sulfate of potash, or banana-peel compost.<br>"
            "• <strong>Calcium (Ca) / Blossom-End Rot:</strong> Sunken black leathery patch on tomato/pepper bottoms. Fix: Keep soil moisture steady (avoid dry-wet swings) + gypsum or calcium foliar feed.<br>"
            "• <strong>Magnesium / Iron:</strong> Green veins with yellow between veins (<em>Mg</em> on old leaves, <em>Fe</em> on young tip leaves). Fix: Epsom salt (5g/L foliar spray) or chelated iron."
        ),
        "followups": ["Best organic sprays & bio-inputs", "How to fix soil pH?", "Ideal moisture for Tomato"]
    },
    {
        "id": "soil_ph_health",
        "title": "Soil pH, Organic Carbon & Salinity",
        "keywords": ["soil ph", "ph level", "acidic", "alkaline", "salinity", "ec", "compost", "vermicompost", "soil health", "mulch", "mulching"],
        "reply": (
            "🌱 <strong>Soil Health, pH &amp; Mulching Guide:</strong><br>"
            "• <strong>Ideal Crop pH:</strong> Most vegetables thrive between <strong>pH 6.0 and 6.8</strong> (Blueberries prefer acidic 4.5–5.5).<br>"
            "• <strong>Too Acidic (&lt;5.5):</strong> Apply agricultural dolomite lime evenly before planting.<br>"
            "• <strong>Too Alkaline (&gt;7.5):</strong> Incorporate elemental sulfur, well-rotted compost, or gypsum to unlock iron/phosphorus.<br>"
            "• <strong>Moisture Retention:</strong> Spread 5–7 cm of dry straw/leaf mulch around plant bases — reduces evaporation by 30–40% and blocks soil-borne blight spores."
        ),
        "followups": ["What is my live soil moisture?", "NPK deficiency symptoms", "Irrigation schedule tips"]
    },
    {
        "id": "organic_ipm",
        "title": "Organic Sprays, Bio-Fungicides & IPM",
        "keywords": ["neem", "organic", "pesticide", "fungicide", "bio", "trichoderma", "bacillus", "pseudomonas", "sticky trap", "companion", "marigold", "garlic", "soap spray"],
        "reply": (
            "🌿 <strong>AgriNova Organic Bio-Control Playbook:</strong><br>"
            "• <strong>Neem Emulsion (Sucking Pests):</strong> Mix <strong>5 ml cold-pressed neem oil + 2 ml mild liquid soap in 1 L lukewarm water</strong>. Shake well and spray leaf undersides at dawn or dusk.<br>"
            "• <strong>Bt Caterpillar Spray:</strong> Apply <em>Bacillus thuringiensis</em> (Bt) bio-spray cleanly for leaf-chewing caterpillars — safe for bees and humans.<br>"
            "• <strong>Fungal Blight Bio-Shield:</strong> Root-drench <em>Trichoderma viride</em> (5g/L) or foliar spray <em>Pseudomonas fluorescens</em> / <em>Bacillus subtilis</em>.<br>"
            "• <strong>Traps &amp; Companion Plants:</strong> Place yellow sticky cards at canopy height for whiteflies/aphids, blue cards for thrips, and border rows with marigolds &amp; basil."
        ),
        "followups": ["How do I treat Early Blight?", "Organic Aphid Control", "Check live camera field now"]
    },
    {
        "id": "weather_stress",
        "title": "Heatwave, Monsoon & Humidity Care",
        "keywords": ["heat", "hot", "summer", "monsoon", "rain", "humidity", "frost", "cold", "sunburn", "scorch"],
        "reply": (
            "🌦️ <strong>Weather &amp; Microclimate Crop Protection:</strong><br>"
            "• <strong>Heatwave (&gt;35°C):</strong> Deep-irrigate at 6:00 AM, add organic mulch, and use 35–50% green shade net during peak afternoon sun to prevent flower drop.<br>"
            "• <strong>Monsoon / High Humidity (&gt;85% RH):</strong> Prune lower dense leaves up to 20 cm above soil, ensure raised-bed drainage, and apply preventive bio-fungicide before heavy rain.<br>"
            "• <strong>Cold / Frost Risk:</strong> Water soil lightly before sunset (moist soil stores heat) and drape breathable frost fleece overnight."
        ),
        "followups": ["Prevent Late Blight in wet weather", "Irrigation schedule tips", "How is my farm right now?"]
    },
    {
        "id": "nursery_rotation",
        "title": "Crop Rotation, Spacing & Transplanting",
        "keywords": ["rotation", "rotate", "spacing", "seedling", "nursery", "transplant", "damping off", "seed"],
        "reply": (
            "🌾 <strong>Nursery, Spacing &amp; Crop Rotation Guide:</strong><br>"
            "• <strong>3-Year Family Rotation:</strong> Never plant Solanaceae (Tomato, Potato, Pepper, Brinjal) in the same bed consecutively; alternate with legumes (Beans/Soybean), cucurbits, or brassicas.<br>"
            "• <strong>Damping-Off Prevention:</strong> Use coco-peat/vermiculite sterilized tray mix treated with <em>Trichoderma</em>, avoid soggy trays.<br>"
            "• <strong>Transplanting:</strong> Harden seedlings in filtered morning light for 4–5 days and transplant in late afternoon with a light root drench."
        ),
        "followups": ["Soil pH & mulching guide", "Organic bio-control playbook", "Nutrient deficiency guide"]
    },
    {
        "id": "thrips_leafminer_mealy",
        "title": "Thrips, Leaf Miners & Mealybugs",
        "keywords": ["thrips", "leaf miner", "leafminer", "mealybug", "mealybugs", "scale", "borer", "fruit borer"],
        "reply": (
            "🔎 <strong>Additional Pest Control (Thrips, Leaf Miners, Mealybugs, Borers):</strong><br>"
            "• <strong>Thrips:</strong> Silvery streaking &amp; upward curling on young leaves. Use <strong>blue sticky traps</strong> + neem oil (5ml/L) or spinosad bio-spray.<br>"
            "• <strong>Leaf Miners:</strong> Winding white squiggly tunnels inside leaves. Crush larvae inside tunnels by pinching gently, remove worst leaves, and spray neem oil weekly.<br>"
            "• <strong>Mealybugs:</strong> White cottony clusters on stems/nodes. Dab small colonies with 70% rubbing alcohol on cotton swabs or spray soapy neem oil; control ants that farm them.<br>"
            "• <strong>Fruit Borers:</strong> Hang pheromone traps and apply <em>Bt</em> or neem seed kernel extract (NSKE 5%) at early flowering."
        ),
        "followups": ["Analyze current camera frame", "Organic Aphid Control", "Whitefly management"]
    },
    {
        "id": "system_help",
        "title": "AgriNova Farm Care Guide",
        "keywords": ["calibrate", "calibration", "sensor", "camera", "flash", "how to use", "help", "agrinova", "delete image", "how does"],
        "reply": (
            "🤖 <strong>AgriNova Smart Farming Guide:</strong><br>"
            "• <strong>Plant Camera Check:</strong> Open <em>Plant Camera</em> (turn <strong>Light ON</strong> in dim light) and click <strong>Capture Image</strong> — photos are saved automatically only when disease or pests are found.<br>"
            "• <strong>Disease &amp; Pest Check:</strong> Upload or capture a close-up photo of a single leaf in good lighting for clear Plant Health Analysis and care steps.<br>"
            "• <strong>Crop Watering &amp; Soil Moisture:</strong> Open <em>Soil Moisture</em> and pick your <strong>Crop Type</strong> to see the target moisture range and whether watering is needed right now. Use <strong>Mark Dry Soil</strong> and <strong>Mark Wet Soil</strong> to fine-tune."
        ),
        "followups": ["How is my farm right now?", "Should I water my crop?", "Ideal moisture for Rice"]
    }
]


LANG_LABELS = {
    "en": {
        "briefing": "📊 <strong>Live AgriNova Farm Summary:</strong><br>",
        "soil_node": "Soil Moisture", "online": "🟢 Online", "offline": "🔴 Offline",
        "irrigate": "⚠️ <strong>Watering needed</strong> (below {th:.0f}% target).",
        "high_moist": "💦 <strong>Soil is wet (&gt;80%)</strong> — pause watering.",
        "safe_moist": "✅ Moisture is within healthy range.",
        "no_soil": "No readings recorded yet.",
        "cam_node": "Plant Camera", "latest_scan": "Latest Plant Analysis",
        "no_scans": "No disease/pest photos saved yet.",
        "recent_alert": "Recent Notification", "no_alerts": "All clear (no active notifications).",
        "alerts": "Notifications",
        "f_status": "How is my farm right now?", "f_blight": "Tomato Early Blight treatment",
        "f_npk": "Soil nutrient deficiency guide", "f_spray": "Organic Neem + Soap spray recipe"
    },
    "ta": {
        "briefing": "📊 <strong>நேரடி AgriNova பண்ணை அறிக்கை:</strong><br>",
        "soil_node": "மண் ஈரப்பதம்", "online": "🟢 இணைப்பில்", "offline": "🔴 இணைப்பில்லை",
        "irrigate": "⚠️ <strong>{th:.0f}% அளவுக்குக் கீழ்</strong> — விரைவில் நீர் பாய்ச்சவும்.",
        "high_moist": "💦 <strong>அதிக ஈரப்பதம் (&gt;80%)</strong> — நீர் பாய்ச்சுவதை நிறுத்தவும்.",
        "safe_moist": "✅ மண் ஈரப்பதம் சரியான அளவில் உள்ளது.",
        "no_soil": "மண் அளவீடுகள் இன்னும் பதிவாகவில்லை.",
        "cam_node": "பயிர் கேமரா", "latest_scan": "சமீபத்திய பயிர் ஆய்வு",
        "no_scans": "நோய்/பூச்சி படங்கள் இன்னும் சேமிக்கப்படவில்லை.",
        "recent_alert": "சமீபத்திய அறிவிப்பு", "no_alerts": "அனைத்தும் நலம் (அறிவிப்புகள் இல்லை).",
        "alerts": "அறிவிப்புகள்",
        "f_status": "📊 நேரடி பண்ணை நிலை", "f_blight": "🍅 ஆரம்ப கருகல் நோய்",
        "f_npk": "🧪 ஊட்டச்சத்து குறைபாடு", "f_spray": "🌿 இயற்கை பூச்சிக்கொல்லி"
    },
    "hi": {
        "briefing": "📊 <strong>लाइव AgriNova फ़ार्म रिपोर्ट:</strong><br>",
        "soil_node": "मिट्टी की नमी", "online": "🟢 ऑनलाइन", "offline": "🔴 ऑफ़लाइन",
        "irrigate": "⚠️ <strong>{th:.0f}% सीमा से कम</strong> — जल्द सिंचाई करें।",
        "high_moist": "💦 <strong>अधिक नमी (&gt;80%)</strong> — सिंचाई रोकें।",
        "safe_moist": "✅ मिट्टी की नमी सुरक्षित स्तर पर है।",
        "no_soil": "अभी कोई नमी रीडिंग दर्ज नहीं हुई है।",
        "cam_node": "फ़सल कैमरा", "latest_scan": "ताज़ा पौधा विश्लेषण",
        "no_scans": "अभी कोई रोग/कीट फ़ोटो सहेजी नहीं गई।",
        "recent_alert": "ताज़ा सूचना", "no_alerts": "सब ठीक है (कोई सक्रिय सूचना नहीं)।",
        "alerts": "सूचनाएँ",
        "f_status": "📊 लाइव फ़ार्म स्थिति", "f_blight": "🍅 अगेती झुलसा",
        "f_npk": "🧪 पोषक तत्व कमी", "f_spray": "🌿 जैविक स्प्रे"
    },
    "te": {
        "briefing": "📊 <strong>లైవ్ AgriNova ఫార్మ్ నివేదిక:</strong><br>",
        "soil_node": "నేల తేమ", "online": "🟢 ఆన్‌లైన్", "offline": "🔴 ఆఫ్‌లైన్",
        "irrigate": "⚠️ <strong>{th:.0f}% పరిమితి కంటే తక్కువ</strong> — త్వరలో నీరు పెట్టండి.",
        "high_moist": "💦 <strong>అధిక తేమ (&gt;80%)</strong> — నీరు ఆపండి.",
        "safe_moist": "✅ నేల తేమ సురక్షిత స్థాయిలో ఉంది.",
        "no_soil": "ఇంకా రీడింగులు నమోదు కాలేదు.",
        "cam_node": "పంట కెమెరా", "latest_scan": "తాజా మొక్క విశ్లేషణ",
        "no_scans": "వ్యాధి/పురుగు ఫోటోలు ఇంకా సేవ్ కాలేదు.",
        "recent_alert": "తాజా నోటిఫికేషన్", "no_alerts": "అంతా బాగుంది (నోటిఫికేషన్లు లేవు).",
        "alerts": "నోటిఫికేషన్లు",
        "f_status": "📊 లైవ్ ఫార్మ్ స్థితి", "f_blight": "🍅 ఎర్లీ బ్లైట్",
        "f_npk": "🧪 పోషక లోపాలు", "f_spray": "🌿 సేంద్రీయ స్ప్రే"
    },
    "kn": {
        "briefing": "📊 <strong>ನೇರ AgriNova ಫಾರ್ಮ್ ವರದಿ:</strong><br>",
        "soil_node": "ಮಣ್ಣಿನ ತೇವಾಂಶ", "online": "🟢 ಆನ್‌ಲೈನ್", "offline": "🔴 ಆಫ್‌ಲೈನ್",
        "irrigate": "⚠️ <strong>{th:.0f}% ಮಿತಿಗಿಂತ ಕಡಿಮೆ</strong> — ಬೇಗ ನೀರು ಹಾಕಿ.",
        "high_moist": "💦 <strong>ಅಧಿಕ ತೇವಾಂಶ (&gt;80%)</strong> — ನೀರು ನಿಲ್ಲಿಸಿ.",
        "safe_moist": "✅ ಮಣ್ಣಿನ ತೇವಾಂಶ ಸುರಕ್ಷಿತ ಮಟ್ಟದಲ್ಲಿದೆ.",
        "no_soil": "ಇನ್ನೂ ಯಾವುದೇ ರೀಡಿಂಗ್ ದಾಖಲಾಗಿಲ್ಲ.",
        "cam_node": "ಬೆಳೆ ಕ್ಯಾಮೆರಾ", "latest_scan": "ಇತ್ತೀಚಿನ ಸಸ್ಯ ವಿಶ್ಲೇಷಣೆ",
        "no_scans": "ಯಾವುದೇ ರೋಗ/ಕೀಟ ಫೋಟೋಗಳಿಲ್ಲ.",
        "recent_alert": "ಇತ್ತೀಚಿನ ಸೂಚನೆ", "no_alerts": "ಎಲ್ಲವೂ ಸರಿಯಾಗಿದೆ (ಸೂಚನೆಗಳಿಲ್ಲ).",
        "alerts": "ಸೂಚನೆಗಳು",
        "f_status": "📊 ನೇರ ಫಾರ್ಮ್ ಸ್ಥಿತಿ", "f_blight": "🍅 ಅರ್ಲಿ ಬ್ಲೈಟ್",
        "f_npk": "🧪 ಪೋಷಕಾಂಶ ಕೊರತೆ", "f_spray": "🌿 ಸಾವಯವ ಸಿಂಪಡಣೆ"
    },
    "es": {
        "briefing": "📊 <strong>Informe en Vivo de AgriNova:</strong><br>",
        "soil_node": "Humedad del Suelo", "online": "🟢 En Línea", "offline": "🔴 Desconectado",
        "irrigate": "⚠️ <strong>Bajo el objetivo de {th:.0f}%</strong> — riegue pronto.",
        "high_moist": "💦 <strong>Humedad alta (&gt;80%)</strong> — pause el riego.",
        "safe_moist": "✅ La humedad está en rango saludable.",
        "no_soil": "Aún no hay lecturas registradas.",
        "cam_node": "Cámara de Cultivo", "latest_scan": "Último Análisis",
        "no_scans": "No hay fotos de defectos guardadas aún.",
        "recent_alert": "Notificación Reciente", "no_alerts": "Todo despejado (sin notificaciones activas).",
        "alerts": "Notificaciones",
        "f_status": "📊 Estado de la Granja", "f_blight": "🍅 Tizón Temprano",
        "f_npk": "🧪 Deficiencias", "f_spray": "🌿 Spray Orgánico"
    }
}


def _clean_farmer_text(text):
    return (
        str(text or "")
        .replace("ESP32-CAM", "Plant Camera")
        .replace("ESP32-WROOM-32E", "Soil Monitor")
        .replace("Sri Eshwar IoT-U1.0", "Soil Monitor")
        .replace("GC2145 2MP Sensor", "HD Crop Lens")
        .replace("DHT11", "Air Weather")
        .replace("GPIO34", "Soil Probe")
        .replace("GPIO27", "Air Weather")
        .replace("GPIO 34", "Soil Probe")
        .replace("GPIO 27", "Air Weather")
        .replace("Auto-Captured Defect:", "Detected Plant Issue:")
        .replace("Photo archived.", "Photo saved.")
    )


def _format_live_farm_report(ctx, lang="en"):
    L = LANG_LABELS.get(lang, LANG_LABELS["en"])
    soil = ctx.get("soil")
    cam = ctx.get("camera", {})
    alerts = ctx.get("notifications", [])
    detections = ctx.get("detections", [])
    crop_water = ctx.get("crop_watering")
    profile = ctx.get("profile") or {}
    threshold = ctx.get("threshold", 30)

    parts = [L["briefing"]]
    if profile.get("farm_name"):
        parts.append(f"• <strong>Farm:</strong> {html.escape(str(profile['farm_name']))}<br>")

    if soil:
        pct = float(soil.get("moisture_pct", 0))
        tlabel = soil.get("time_label", "--")
        is_online = ctx.get("soil_online", False)
        status_txt = L["online"] if is_online else L["offline"]
        if crop_water:
            c_name = html.escape(str(crop_water.get("crop_name", "Crop")))
            c_min = crop_water.get("required_min_pct", int(threshold))
            c_max = crop_water.get("required_max_pct", 75)
            if crop_water.get("status") == "water_needed":
                advice = f"⚠️ <strong>Water needed for {c_name}:</strong> target is {c_min}%–{c_max}% (short by {crop_water.get('deficit_pct', 0)}%)."
            elif crop_water.get("status") == "over_watered":
                advice = f"💦 <strong>Pause watering for {c_name}:</strong> above {c_max}% target."
            else:
                advice = f"✅ <strong>Ideal for {c_name}:</strong> inside {c_min}%–{c_max}% target."
        elif pct < threshold:
            advice = L["irrigate"].format(th=threshold)
        elif pct > 80:
            advice = L["high_moist"]
        else:
            advice = L["safe_moist"]

        parts.append(
            f"• <strong>{L['soil_node']} ({status_txt}):</strong> <strong>{pct:.1f}%</strong> "
            f"(Updated {html.escape(str(tlabel))}) — {advice}<br>"
        )
    else:
        parts.append(f"• <strong>{L['soil_node']}:</strong> {L['no_soil']}<br>")

    cam_stat = L["online"] if cam.get("online") else L["offline"]
    parts.append(f"• <strong>{L['cam_node']}:</strong> {cam_stat}<br>")

    if detections:
        d = detections[0]
        parts.append(
            f"• <strong>{L['latest_scan']}:</strong> {html.escape(str(d.get('prediction', '--')))} "
            f"({d.get('confidence', 0)}% @ {html.escape(str(d.get('time_label', '--')))})<br>"
        )
    else:
        parts.append(f"• <strong>{L['latest_scan']}:</strong> {L['no_scans']}<br>")

    if alerts:
        t_clean = html.escape(_clean_farmer_text(alerts[0].get("title", "Notification")))
        m_clean = html.escape(_clean_farmer_text(alerts[0].get("message", "")))
        parts.append(f"• <strong>{L['recent_alert']}:</strong> {t_clean} — {m_clean}")
    else:
        parts.append(f"• <strong>{L['alerts']}:</strong> {L['no_alerts']}")

    return "".join(parts)


def _format_disease_entry(key, info):
    status_badge = "⚠️ Pathogen Detected" if info.get("is_diseased") else "🌿 Healthy Crop Reference"
    extra = []
    if info.get("pathogen") and info.get("pathogen") != "None":
        extra.append(f"• <strong>Pathogen:</strong> {html.escape(info['pathogen'])} <em>(Severity: {html.escape(info.get('severity', 'Moderate'))})</em><br>")
    if info.get("organic_treatment"):
        extra.append(f"• <strong>Organic Bio-Control:</strong> {html.escape(info['organic_treatment'])}<br>")
    if info.get("favorable_conditions"):
        extra.append(f"• <strong>Favorable Weather:</strong> {html.escape(info['favorable_conditions'])}<br>")
    return (
        f"🍃 <strong>{html.escape(info.get('display_name', key))}</strong> <em>({status_badge})</em><br>"
        f"• <strong>Crop:</strong> {html.escape(info.get('crop', 'General'))}<br>"
        + "".join(extra) +
        f"• <strong>Symptoms:</strong> {html.escape(info.get('symptoms', ''))}<br>"
        f"• <strong>Treatment:</strong> {html.escape(info.get('treatment', ''))}<br>"
        f"• <strong>Prevention:</strong> {html.escape(info.get('prevention', ''))}"
    )


def _format_pest_entry(info):
    sci = f" <em>({html.escape(info['scientific_name'])})</em>" if info.get("scientific_name") else ""
    crops = f"• <strong>Target Crops:</strong> {html.escape(info['target_crops'])}<br>" if info.get("target_crops") else ""
    traps = f"• <strong>Traps &amp; Lures:</strong> {html.escape(info['traps_and_lures'])}<br>" if info.get("traps_and_lures") else ""
    org = info.get("organic_control") or info.get("treatment", "")
    return (
        f"🐛 <strong>{html.escape(info.get('pest_name', 'Crop Pest'))}</strong>{sci} "
        f"<em>(Risk: {html.escape(info.get('risk_level', 'Moderate'))})</em><br>"
        f"{crops}"
        f"• <strong>Damage Signs:</strong> {html.escape(info.get('damage', ''))}<br>"
        f"• <strong>Organic Bio-Control:</strong> {html.escape(org)}<br>"
        f"{traps}"
        f"• <strong>Prevention:</strong> {html.escape(info.get('prevention', ''))}"
    )


def generate_chat_reply(query, live_context=None, lang="en"):
    """
    Generates an accurate, context-aware agronomic reply + clickable follow-up prompts.
    Supports English + multilingual quick prompts / farm status reports.
    """
    live_context = live_context or {}
    L = LANG_LABELS.get(lang, LANG_LABELS["en"])
    q = (query or "").strip()
    lower = q.lower()
    tokens = set(re.findall(r"[a-z0-9]+", lower))

    # Map localized UI chip phrases to canonical intents seamlessly
    localized_map = [
        (["நேரடி பண்ணை", "लाइव फ़ार्म", "లైవ్ ఫార్మ్", "ನೇರ ಫಾರ್ಮ್", "estado de la granja", "📊"], "how is my farm right now?"),
        (["ஆரம்ப கருகல்", "अगेती झुलसा", "ఎర్లీ బ్లైట్", "ಅರ್ಲಿ ಬ್ಲೈಟ್", "tizón temprano", "🍅"], "tomato early blight"),
        (["நீர்ப்பாசன", "सिंचाई", "నీటిపారుదల", "ನೀರಾವರಿ", "guía de riego", "💧"], "irrigation schedule soil moisture"),
        (["ஊட்டச்சத்து", "पोषक तत्व", "పోషక", "ಪೋಷಕಾಂಶ", "deficiencias", "🧪"], "npk nutrient deficiency"),
        (["இயற்கை பூச்சிக்கொல்லி", "जैविक स्प्रे", "సేంద్రీయ స్ప్రే", "ಸಾವಯವ ಸಿಂಪಡಣೆ", "spray orgánico", "🌿"], "organic neem spray"),
    ]
    for keys, mapped in localized_map:
        if any(k in lower for k in keys):
            lower = mapped
            tokens = set(re.findall(r"[a-z0-9]+", lower))
            break

    # 0. Greeting & Polite Help
    if lower in {"hi", "hello", "hey", "vanakkam", "namaste", "hola", "good morning", "good evening"}:
        name = html.escape(str((live_context.get("profile") or {}).get("full_name") or "Farmer"))
        return {
            "reply": (
                f"👋 Hello <strong>{name}</strong>! I'm ready to help with your crops, watering decisions, "
                "plant diseases, pests, and soil care. You can also paste or attach a leaf photo anytime!"
            ),
            "category": "greeting",
            "followups": [L["f_status"], "Should I water my crop?", L["f_blight"], L["f_spray"]]
        }

    # 0B. Context-aware follow-up resolution using previous chat history
    recent_history = live_context.get("recent_history") or []
    followup_cues = ["prevent", "prevention", "spray", "organic", "treat", "cure", "how to fix", "it", "this", "that"]
    if len(tokens) <= 6 and any(c in lower for c in followup_cues) and recent_history:
        for prev in reversed(recent_history):
            if prev.get("sender") == "user":
                prev_txt = re.sub(r"<[^>]+>", " ", prev.get("content", "")).strip()
                if prev_txt and len(prev_txt) > 3 and prev_txt.lower() != lower:
                    combined = f"{prev_txt} {lower}".lower()
                    # Avoid infinite status recursion
                    if "farm" not in prev_txt.lower():
                        lower = combined
                        tokens = set(re.findall(r"[a-z0-9]+", lower))
                    break

    # 1. Crop Watering Requirement Query (Specific crop moisture check & YES/NO water advice)
    crop_profiles = live_context.get("crop_profiles") or {}
    water_words = {"water", "watering", "irrigate", "irrigation", "moisture", "dry", "wet", "need", "needs", "require", "required"}
    if tokens & water_words:
        soil = live_context.get("soil")
        cur_pct = float(soil.get("moisture_pct", 0.0)) if soil else None
        matched_crop = None
        for ckey, cprof in crop_profiles.items():
            cname_words = [w for w in re.findall(r"[a-z]+", cprof.get("name", "").lower()) if len(w) > 2]
            if ckey in lower or any(w in tokens for w in cname_words):
                matched_crop = (ckey, cprof)
                break
        if matched_crop:
            ckey, cprof = matched_crop
            cmin, cmax = cprof["min"], cprof["max"]
            if cur_pct is not None:
                if cur_pct < cmin:
                    decision = f"💧 <strong>YES — Water Needed Now</strong> (current moisture is <strong>{cur_pct:.1f}%</strong>, short by <strong>{cmin - cur_pct:.1f}%</strong>)."
                elif cur_pct > cmax:
                    decision = f"🌊 <strong>NO — Pause Watering</strong> (current moisture is <strong>{cur_pct:.1f}%</strong>, above {cmax}%)."
                else:
                    decision = f"✅ <strong>NO — Moisture Is Ideal</strong> (current moisture <strong>{cur_pct:.1f}%</strong> is within {cmin}%–{cmax}%)."
            else:
                decision = "📡 Connect soil monitoring or check the Soil Moisture page for your live reading."
            return {
                "reply": (
                    f"🌾 <strong>Watering Guide for {html.escape(cprof['name'])}:</strong><br>"
                    f"• <strong>Required Soil Moisture:</strong> <strong>{cmin}% – {cmax}%</strong><br>"
                    f"• <strong>Current Decision:</strong> {decision}<br>"
                    f"• <strong>Care Tip:</strong> {html.escape(cprof.get('tip', ''))}"
                ),
                "category": "crop_watering",
                "followups": [L["f_status"], "Irrigation & mulching tips", "Ideal moisture for Rice"]
            }

    # 1B. Live Farm Status / Moisture / Irrigation Decision Intent
    status_triggers = [
        "my farm", "farm status", "how is my", "report", "briefing", "summary",
        "right now", "currently", "live reading", "should i water", "need water",
        "my soil", "my moisture", "my camera", "recent alert", "latest detection",
        "latest scan", "health check"
    ]
    if any(t in lower for t in status_triggers) or (tokens & {"status", "live", "today", "briefing"} and tokens & {"farm", "soil", "moisture", "camera", "crop", "plant", "alert"}):
        return {
            "reply": _format_live_farm_report(live_context, lang=lang),
            "category": "live_telemetry",
            "followups": [L["f_blight"], "Should I water my crop?", L["f_npk"], L["f_spray"]]
        }

    # 2. Match Pest Knowledge Base directly (using expanded SQLite ai_pest_catalog)
    pest_aliases = {
        "caterpillar": ["caterpillar", "caterpillars", "armyworm", "larva", "worm", "chewed", "holes in leaf"],
        "whiteflies": ["whitefly", "whiteflies", "white fly", "honeydew", "sooty mold"],
        "aphids": ["aphid", "aphids", "greenfly", "blackfly", "sticky shoot"],
        "spider_mites": ["spider mite", "spider mites", "mite", "mites", "webbing", "stippling"],
        "thrips": ["thrips", "silvery", "blue trap"],
        "leaf_miners": ["leaf miner", "leafminer", "tunnel", "winding trail"],
        "mealybugs": ["mealybug", "mealybugs", "cottony"],
        "fruit_borer": ["fruit borer", "shoot borer", "borer", "helicoverpa"]
    }
    try:
        db_pests = {r["pest_key"]: r for r in db.get_all_pests()}
    except Exception:
        db_pests = {}

    for pest_key, aliases in pest_aliases.items():
        if any(a in lower for a in aliases):
            entry = db_pests.get(pest_key) or PEST_KNOWLEDGE.get(pest_key)
            if entry:
                return {
                    "reply": _format_pest_entry(entry),
                    "category": "pest_control",
                    "followups": [L["f_spray"], L["f_status"], "Scan live camera frame"]
                }

    # 3. Match Specific Plant Disease in full SQLite ai_disease_catalog (52+ crop conditions)
    best_disease = None
    best_score = 0
    stop_words = {"the", "a", "an", "in", "on", "of", "for", "how", "to", "what", "is", "my", "cure", "treat", "prevent", "control", "disease", "plant", "leaf", "leaves", "healthy", "symptoms", "treatment"}
    q_words = {w for w in tokens if w not in stop_words and len(w) > 2}

    try:
        catalog_rows = db.get_all_diseases()
        disease_items = [(r["label_key"], r) for r in catalog_rows]
    except Exception:
        disease_items = list(DISEASE_KNOWLEDGE.items())

    disease_phrases = [
        "early blight", "late blight", "leaf mold", "septoria", "bacterial spot",
        "target spot", "yellow leaf curl", "mosaic virus", "common rust",
        "northern leaf blight", "gray leaf spot", "apple scab", "black rot",
        "cedar apple rust", "black measles", "esca", "powdery mildew", "leaf scorch",
        "citrus greening", "huanglongbing", "rice blast", "bacterial leaf blight",
        "leaf curl", "anthracnose", "phomopsis", "panama wilt", "sigatoka",
        "fusarium wilt", "tikka", "purple blotch", "downy mildew", "leaf blotch", "red rot"
    ]

    for key, info in disease_items:
        if not info.get("is_diseased") and "healthy" not in lower:
            continue
        haystack = f"{key} {info.get('display_name', '')} {info.get('crop', '')} {info.get('pathogen', '')} {info.get('symptoms', '')}".lower()
        score = 0
        for w in q_words:
            if w in haystack:
                if w in info.get("crop", "").lower() or w in info.get("display_name", "").lower():
                    score += 4
                else:
                    score += 1
        disp_clean = re.sub(r"[^a-z0-9 ]", " ", info.get("display_name", "").lower())
        for phrase in disease_phrases:
            if phrase in lower and phrase in disp_clean:
                score += 8
        if score > best_score:
            best_score = score
            best_disease = (key, info)

    if best_disease and best_score >= 4:
        key, info = best_disease
        return {
            "reply": _format_disease_entry(key, info),
            "category": "disease_guide",
            "followups": [L["f_spray"], "Crop rotation & spacing tips", "Scan live camera frame"]
        }

    # 4. Score Agronomy Playbooks
    best_pb = None
    best_pb_score = 0
    for pb in AGRONOMY_PLAYBOOKS:
        score = 0
        for kw in pb["keywords"]:
            if kw in lower:
                score += 3 + len(kw.split())
        if score > best_pb_score:
            best_pb_score = score
            best_pb = pb

    if best_pb and best_pb_score >= 3:
        return {
            "reply": best_pb["reply"],
            "category": best_pb["id"],
            "followups": best_pb["followups"]
        }

    # 5. Friendly Greeting / Open Question Fallback with Live Summary Snippet
    soil = live_context.get("soil")
    live_line = ""
    if soil:
        live_line = f"<br><br>📡 <em>Live Field Snapshot: Soil moisture is currently <strong>{soil.get('moisture_pct', '--')}%</strong>.</em>"

    return {
        "reply": (
            f"🌱 <strong>AgriNova Farm Assistant:</strong><br>"
            f"I didn't find an exact match for <em>\"{html.escape(q)}\"</em>, so here is how I can help right away:<br>"
            "• Ask about <strong>crop watering needs</strong> (e.g., <em>\"Does Tomato need water?\"</em> or <em>\"Ideal moisture for Rice\"</em>).<br>"
            "• Ask about <strong>plant diseases or pests</strong> (e.g., <em>\"Early blight treatment\"</em>, <em>\"Whiteflies\"</em>, <em>\"Yellow leaves\"</em>).<br>"
            "• Ask <strong>\"How is my farm right now?\"</strong> for your live summary, or paste/attach a leaf photo using 📷!"
            f"{live_line}"
        ),
        "category": "general",
        "followups": [L["f_status"], "Does Tomato need water?", L["f_blight"], L["f_spray"]]
    }
