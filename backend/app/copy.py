"""Customer-facing copy in four languages. Every sentence the customer can receive is here.

House rules: never promise refunds, discounts, free delivery or a delivered parcel; never say an
action is done unless the TMS accepted it; plain words, short sentences, no blame.
"""

from datetime import date

LANGS = ("en", "hi", "hinglish", "ta")
LANG_NAMES = {"en": "English", "hi": "Hindi", "hinglish": "Hinglish", "ta": "Tamil"}

SLOTS = {
    "en": {"morning": "morning", "afternoon": "afternoon", "evening": "evening"},
    "hi": {"morning": "सुबह", "afternoon": "दोपहर", "evening": "शाम"},
    "hinglish": {"morning": "subah", "afternoon": "dopahar", "evening": "shaam"},
    "ta": {"morning": "காலை", "afternoon": "மதியம்", "evening": "மாலை"},
}
_EN_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_EN_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DAYS = {
    "en": _EN_DAYS,
    "hinglish": _EN_DAYS,
    "hi": ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
    "ta": ["திங்கள்", "செவ்வாய்", "புதன்", "வியாழன்", "வெள்ளி", "சனி", "ஞாயிறு"],
}
MONTHS = {
    "en": _EN_MONTHS,
    "hinglish": _EN_MONTHS,
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    "ta": ["ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்", "செப்டம்பர்", "அக்டோபர்", "நவம்பர்", "டிசம்பர்"],
}  # fmt: skip


def day_label(d: date, lang: str) -> str:
    if lang == "ta":  # Tamil names the month first
        return f"{MONTHS[lang][d.month - 1]} {d.day}, {DAYS[lang][d.weekday()]}"
    return f"{DAYS[lang][d.weekday()]}, {d.day} {MONTHS[lang][d.month - 1]}"


T: dict[str, dict[str, str]] = {
    # Opening messages, one per failure reason ------------------------------------------------
    "hello": {
        "en": "Hello, this is Dellivery's automated delivery assistant, about your {brand} order ({item}).",
        "hi": "नमस्ते, मैं Dellivery का ऑटोमेटेड डिलीवरी असिस्टेंट हूँ। यह संदेश आपके {brand} ऑर्डर ({item}) के बारे में है।",
        "hinglish": "Namaste, main Dellivery ka automated delivery assistant hoon. Yeh message aapke {brand} order ({item}) ke baare mein hai.",
        "ta": "வணக்கம், நான் Dellivery-யின் தானியங்கி டெலிவரி உதவியாளர். இது உங்கள் {brand} ஆர்டர் ({item}) பற்றிய செய்தி.",
    },
    "open_unreachable": {
        "en": "Our courier tried to deliver it but could not reach you. Which day and time suits you for the next attempt: morning, afternoon or evening?",
        "hi": "हमारा कूरियर डिलीवरी के लिए आया था, लेकिन आपसे संपर्क नहीं हो पाया। दोबारा डिलीवरी के लिए कौन सा दिन और समय ठीक रहेगा: सुबह, दोपहर या शाम?",
        "hinglish": "Hamara courier delivery ke liye aaya tha, lekin aapse contact nahi ho paya. Dobara delivery ke liye kaunsa din aur time theek rahega: subah, dopahar ya shaam?",
        "ta": "எங்கள் டெலிவரி ஊழியர் வந்தார், ஆனால் உங்களைத் தொடர்பு கொள்ள முடியவில்லை. மீண்டும் டெலிவரி செய்ய எந்த நாள், எந்த நேரம் வசதி: காலை, மதியம் அல்லது மாலை?",
    },
    "open_future": {
        "en": "You asked our courier to come at another time. Which day and time suits you: morning, afternoon or evening?",
        "hi": "आपने हमारे कूरियर से बाद में आने को कहा था। कौन सा दिन और समय ठीक रहेगा: सुबह, दोपहर या शाम?",
        "hinglish": "Aapne hamare courier ko baad mein aane ko kaha tha. Kaunsa din aur time theek rahega: subah, dopahar ya shaam?",
        "ta": "வேறு நேரத்தில் வரும்படி எங்கள் டெலிவரி ஊழியரிடம் சொல்லியிருந்தீர்கள். எந்த நாள், எந்த நேரம் வசதி: காலை, மதியம் அல்லது மாலை?",
    },
    "open_address_house": {
        "en": "Our courier could not find you because the address is incomplete. Please send your house or flat number with the street, a nearby landmark, and the 6-digit pincode.",
        "hi": "पता अधूरा होने की वजह से कूरियर आप तक नहीं पहुँच पाया। कृपया मकान या फ़्लैट नंबर के साथ गली/इलाका, पास का लैंडमार्क और 6 अंकों का पिनकोड भेजें।",
        "hinglish": "Address adhura hone ki wajah se courier aap tak nahi pahunch paya. Please ghar ya flat number, gali ya area, paas ka landmark aur 6 digit ka pincode bhejein.",
        "ta": "முகவரி முழுமையாக இல்லாததால் டெலிவரி ஊழியரால் உங்களை வந்தடைய முடியவில்லை. வீடு அல்லது ஃபிளாட் எண் மற்றும் தெரு, அருகிலுள்ள அடையாளம் (landmark), 6 இலக்க பின்கோடு ஆகியவற்றை அனுப்புங்கள்.",
    },
    "open_address_landmark": {
        "en": "Our courier could not locate your address. Please send a well-known landmark near you, and correct the address or pincode if anything is wrong.",
        "hi": "कूरियर को आपका पता नहीं मिल पाया। कृपया पास का कोई जाना-पहचाना लैंडमार्क भेजें। पता या पिनकोड गलत हो तो सही पता भी भेज दें।",
        "hinglish": "Courier ko aapka address nahi mil paya. Please paas ka koi jaana-pehchana landmark bhejein. Address ya pincode galat ho toh sahi address bhi bhej dein.",
        "ta": "டெலிவரி ஊழியரால் உங்கள் முகவரியைக் கண்டுபிடிக்க முடியவில்லை. அருகில் உள்ள, எல்லோருக்கும் தெரிந்த ஒரு இடத்தின் பெயரை (landmark) அனுப்புங்கள். முகவரி அல்லது பின்கோடு தவறாக இருந்தால் சரியானதையும் அனுப்புங்கள்.",
    },
    "open_address_pincode": {
        "en": "The pincode on your order does not match the address, so our courier could not deliver. Please send your correct address with a nearby landmark and the 6-digit pincode.",
        "hi": "आपके ऑर्डर का पिनकोड पते से मेल नहीं खाता, इसलिए डिलीवरी नहीं हो पाई। कृपया सही पता, पास का लैंडमार्क और 6 अंकों का पिनकोड भेजें।",
        "hinglish": "Aapke order ka pincode address se match nahi karta, isliye delivery nahi ho payi. Please sahi address, paas ka landmark aur 6 digit ka pincode bhejein.",
        "ta": "உங்கள் ஆர்டரில் உள்ள பின்கோடு முகவரியுடன் பொருந்தவில்லை, அதனால் டெலிவரி செய்ய முடியவில்லை. சரியான முகவரி, அருகிலுள்ள அடையாளம் (landmark), 6 இலக்க பின்கோடு ஆகியவற்றை அனுப்புங்கள்.",
    },
    "open_cod": {
        "en": "The cash payment of ₹{amount} was not ready when our courier came. You can pay online instead, or choose a new delivery time. Which would you like?",
        "hi": "जब कूरियर आया था, तब ₹{amount} कैश तैयार नहीं था। आप ऑनलाइन भुगतान कर सकते हैं या डिलीवरी का नया समय चुन सकते हैं। आप क्या चाहेंगे?",
        "hinglish": "Jab courier aaya tha tab ₹{amount} cash ready nahi tha. Aap online pay kar sakte hain ya delivery ka naya time chun sakte hain. Aap kya chahenge?",
        "ta": "டெலிவரி ஊழியர் வந்தபோது ₹{amount} ரொக்கம் தயாராக இல்லை. நீங்கள் ஆன்லைனில் செலுத்தலாம் அல்லது புதிய டெலிவரி நேரத்தைத் தேர்வு செய்யலாம். எது வேண்டும்?",
    },
    "open_refused": {
        "en": "Our courier noted that the parcel was not accepted at the door. Would you still like to receive it? If yes, tell us a day and time. If not, we can return it to the seller.",
        "hi": "कूरियर ने बताया कि पार्सल नहीं लिया गया। क्या आप इसे अब भी लेना चाहते हैं? अगर हाँ, तो दिन और समय बताइए। अगर नहीं, तो हम इसे विक्रेता को वापस भेज सकते हैं।",
        "hinglish": "Courier ne bataya ki parcel accept nahi hua. Kya aap ise ab bhi lena chahte hain? Agar haan, toh din aur time bataiye. Agar nahi, toh hum ise seller ko wapas bhej sakte hain.",
        "ta": "டெலிவரியின்போது பார்சலை வாங்கிக்கொள்ளவில்லை என்று டெலிவரி ஊழியர் தெரிவித்தார். இன்னும் அது வேண்டுமா? ஆம் என்றால் நாளும் நேரமும் சொல்லுங்கள். வேண்டாம் என்றால் நாங்கள் அதை விற்பனையாளருக்குத் திருப்பி அனுப்ப முடியும்.",
    },
    "open_not_ordered": {
        "en": "Our courier noted that this order may not have been placed by you. Could someone at home have ordered it? If you want it, tell us a day and time. If not, we can return it to the seller.",
        "hi": "कूरियर ने बताया कि शायद यह ऑर्डर आपने नहीं किया था। क्या घर में किसी और ने किया होगा? अगर आपको यह चाहिए तो दिन और समय बताइए। अगर नहीं, तो हम इसे विक्रेता को वापस भेज सकते हैं।",
        "hinglish": "Courier ne bataya ki shayad yeh order aapne nahi kiya tha. Kya ghar mein kisi aur ne kiya hoga? Agar aapko yeh chahiye toh din aur time bataiye. Agar nahi, toh hum ise seller ko wapas bhej sakte hain.",
        "ta": "இந்த ஆர்டரை நீங்கள் செய்யாமல் இருக்கலாம் என்று டெலிவரி ஊழியர் தெரிவித்தார். வீட்டில் வேறு யாராவது ஆர்டர் செய்திருக்கலாமா? வேண்டும் என்றால் நாளும் நேரமும் சொல்லுங்கள். வேண்டாம் என்றால் நாங்கள் அதை விற்பனையாளருக்குத் திருப்பி அனுப்ப முடியும்.",
    },
    "stop_hint": {
        "en": "Reply STOP if you do not want these messages.",
        "hi": "ये संदेश नहीं चाहिए तो STOP लिखें।",
        "hinglish": "Yeh messages nahi chahiye toh STOP likhein.",
        "ta": "இந்தச் செய்திகள் வேண்டாம் என்றால் STOP என்று அனுப்புங்கள்.",
    },
    "already_closed": {
        "en": "This shipment does not need any action from you right now. If something looks wrong, reply HELP and our delivery team will check.",
        "hi": "इस पार्सल के लिए अभी आपको कुछ करने की ज़रूरत नहीं है। कुछ गलत लगे तो HELP लिखें, हमारी डिलीवरी टीम देख लेगी।",
        "hinglish": "Is parcel ke liye abhi aapko kuch karne ki zaroorat nahi hai. Kuch galat lage toh HELP likhein, hamari delivery team check karegi.",
        "ta": "இந்தப் பார்சலுக்கு இப்போது நீங்கள் எதுவும் செய்யத் தேவையில்லை. ஏதேனும் தவறாகத் தோன்றினால் HELP என்று அனுப்புங்கள், எங்கள் டெலிவரி குழு பார்க்கும்.",
    },
    "reminder": {
        "en": "A quick reminder about your {brand} order. It is waiting for your reply. {question}",
        "hi": "आपके {brand} ऑर्डर के बारे में एक रिमाइंडर। हमें आपके जवाब का इंतज़ार है। {question}",
        "hinglish": "Aapke {brand} order ke baare mein ek reminder. Hum aapke reply ka wait kar rahe hain. {question}",
        "ta": "உங்கள் {brand} ஆர்டர் பற்றிய ஒரு நினைவூட்டல். உங்கள் பதிலுக்காகக் காத்திருக்கிறோம். {question}",
    },
    # Collecting a slot -------------------------------------------------------------------------
    "ask_when": {
        "en": "Which day and time should we come: morning, afternoon or evening? We can deliver on {days}.",
        "hi": "हम किस दिन और किस समय आएँ: सुबह, दोपहर या शाम? हम {days} को डिलीवरी कर सकते हैं।",
        "hinglish": "Hum kis din aur kis time aayein: subah, dopahar ya shaam? Hum {days} ko delivery kar sakte hain.",
        "ta": "எந்த நாள், எந்த நேரம் வரலாம்: காலை, மதியம் அல்லது மாலை? {days} அன்று டெலிவரி செய்யலாம்.",
    },
    "ask_day": {
        "en": "Got it, {slot}. Which day? We can deliver on {days}.",
        "hi": "ठीक है, {slot} का समय। कौन सा दिन? हम {days} को डिलीवरी कर सकते हैं।",
        "hinglish": "Theek hai, {slot} ka time. Kaunsa din? Hum {days} ko delivery kar sakte hain.",
        "ta": "சரி, {slot} நேரம். எந்த நாள்? {days} அன்று டெலிவரி செய்யலாம்.",
    },
    "ask_slot": {
        "en": "Got it, {day}. Which time suits you: {slots}?",
        "hi": "ठीक है, {day}। कौन सा समय ठीक रहेगा: {slots}?",
        "hinglish": "Theek hai, {day}. Kaunsa time theek rahega: {slots}?",
        "ta": "சரி, {day}. எந்த நேரம் வசதி: {slots}?",
    },
    "ask_slot_one": {
        "en": 'Got it, {day}. Only {slots} is left that day. If that suits you, reply "{slots}", or tell me another day.',
        "hi": 'ठीक है, {day}। उस दिन अब सिर्फ़ {slots} का समय बचा है। ठीक हो तो "{slots}" लिखें, या कोई दूसरा दिन बताइए।',
        "hinglish": 'Theek hai, {day}. Us din ab sirf {slots} ka time bacha hai. Theek ho toh "{slots}" likhein, ya koi doosra din bataiye.',
        "ta": 'சரி, {day}. அன்று {slots} நேரம் மட்டுமே உள்ளது. சரி என்றால் "{slots}" என்று அனுப்புங்கள், அல்லது வேறு நாள் சொல்லுங்கள்.',
    },
    "ask_slot_next": {
        "en": "The next day we can come is {day}. Which time suits you: {slots}?",
        "hi": "इसके बाद हम {day} को आ सकते हैं। कौन सा समय ठीक रहेगा: {slots}?",
        "hinglish": "Iske baad hum {day} ko aa sakte hain. Kaunsa time theek rahega: {slots}?",
        "ta": "அடுத்து {day} அன்று வரலாம். எந்த நேரம் வசதி: {slots}?",
    },
    "sunday": {
        "en": "We do not deliver on Sundays.",
        "hi": "रविवार को डिलीवरी नहीं होती।",
        "hinglish": "Sunday ko delivery nahi hoti.",
        "ta": "ஞாயிற்றுக்கிழமை டெலிவரி இல்லை.",
    },
    "too_far": {
        "en": "We can only book up to 3 days ahead.",
        "hi": "हम केवल अगले 3 दिनों तक की बुकिंग कर सकते हैं।",
        "hinglish": "Hum sirf agle 3 din tak ki booking kar sakte hain.",
        "ta": "அடுத்த 3 நாட்களுக்குள் மட்டுமே பதிவு செய்ய முடியும்.",
    },
    "past": {
        "en": "That date has already passed.",
        "hi": "वह तारीख निकल चुकी है।",
        "hinglish": "Woh date nikal chuki hai.",
        "ta": "அந்தத் தேதி கடந்துவிட்டது.",
    },
    "slot_passed": {
        "en": "It is too late to book that time today.",
        "hi": "आज के उस समय के लिए अब बुकिंग नहीं हो सकती।",
        "hinglish": "Aaj ke us time ke liye ab booking nahi ho sakti.",
        "ta": "இன்று அந்த நேரத்திற்கு இனி பதிவு செய்ய முடியாது.",
    },
    # Collecting an address --------------------------------------------------------------------
    "ask_address": {
        "en": "Please send your full address: house or flat number with the street, a nearby landmark, and the 6-digit pincode.",
        "hi": "कृपया अपना पूरा पता भेजें: मकान या फ़्लैट नंबर के साथ गली/इलाका, पास का लैंडमार्क और 6 अंकों का पिनकोड।",
        "hinglish": "Please apna poora address bhejein: ghar ya flat number, gali ya area, paas ka landmark aur 6 digit ka pincode.",
        "ta": "உங்கள் முழு முகவரியை அனுப்புங்கள்: வீடு அல்லது ஃபிளாட் எண் மற்றும் தெரு, அருகிலுள்ள அடையாளம் (landmark), 6 இலக்க பின்கோடு.",
    },
    "ask_house": {
        "en": "Thank you. Please also send the house or flat number with the street or area name.",
        "hi": "धन्यवाद। कृपया मकान या फ़्लैट नंबर और गली या इलाके का नाम भी भेजें।",
        "hinglish": "Thank you. Please house ya flat number aur street ya area ka naam bhi bhejein.",
        "ta": "நன்றி. வீடு அல்லது ஃபிளாட் எண்ணையும் தெரு அல்லது பகுதியின் பெயரையும் அனுப்புங்கள்.",
    },
    "ask_landmark": {
        "en": 'Thank you. Which landmark is near you? For example a shop, school or temple. If there is none, reply "no landmark".',
        "hi": 'धन्यवाद। आपके पते के पास कौन सा लैंडमार्क है? जैसे कोई दुकान, स्कूल या मंदिर। अगर नहीं है तो "लैंडमार्क नहीं है" लिखें।',
        "hinglish": 'Thank you. Aapke address ke paas kaunsa landmark hai? Jaise koi dukaan, school ya mandir. Agar nahi hai toh "no landmark" likhein.',
        "ta": 'நன்றி. அருகில் என்ன அடையாளம் (landmark) உள்ளது? உதாரணமாக கடை, பள்ளி அல்லது கோயில். இல்லையென்றால் "அடையாளம் இல்லை" என்று அனுப்புங்கள்.',
    },
    "ask_pincode": {
        "en": "Thank you. Please also send the 6-digit pincode.",
        "hi": "धन्यवाद। कृपया 6 अंकों का पिनकोड भी भेजें।",
        "hinglish": "Thank you. Please 6 digit ka pincode bhi bhejein.",
        "ta": "நன்றி. 6 இலக்க பின்கோடையும் அனுப்புங்கள்.",
    },
    "bad_pincode": {
        "en": "The pincode {pincode} does not look right. An Indian pincode has 6 digits. Please check it and send it again.",
        "hi": "पिनकोड {pincode} सही नहीं लग रहा। पिनकोड में 6 अंक होते हैं। कृपया जाँचकर दोबारा भेजें।",
        "hinglish": "Pincode {pincode} sahi nahi lag raha. Pincode mein 6 digit hote hain. Please check karke dobara bhejein.",
        "ta": "பின்கோடு {pincode} தவறாக இருக்கலாம். பின்கோடு 6 இலக்கங்கள் கொண்டது. சரிபார்த்து மீண்டும் அனுப்புங்கள்.",
    },
    "unserviceable": {
        "en": "We do not deliver to pincode {pincode} at the moment. Please check the pincode, or send another address where we can deliver.",
        "hi": "हम अभी पिनकोड {pincode} पर डिलीवरी नहीं करते। कृपया पिनकोड जाँच लें या कोई दूसरा पता भेजें जहाँ डिलीवरी हो सके।",
        "hinglish": "Hum abhi pincode {pincode} par delivery nahi karte. Please pincode check karein ya koi doosra address bhejein jahan delivery ho sake.",
        "ta": "பின்கோடு {pincode} பகுதிக்கு இப்போது டெலிவரி இல்லை. பின்கோடைச் சரிபார்க்கவும், அல்லது டெலிவரி செய்யக்கூடிய வேறு முகவரியை அனுப்புங்கள்.",
    },
    "pincode_check_down": {
        "en": "I could not check that pincode just now, so I have not changed your address yet. Our delivery team will check it and reply here.",
        "hi": "अभी यह पिनकोड जाँचा नहीं जा सका, इसलिए आपका पता अभी बदला नहीं गया है। हमारी डिलीवरी टीम जाँचकर यहीं जवाब देगी।",
        "hinglish": "Abhi yeh pincode check nahi ho paya, isliye aapka address abhi change nahi hua hai. Hamari delivery team check karke yahin reply karegi.",
        "ta": "இப்போது அந்தப் பின்கோடைச் சரிபார்க்க முடியவில்லை, அதனால் உங்கள் முகவரி இன்னும் மாற்றப்படவில்லை. எங்கள் டெலிவரி குழு சரிபார்த்து இங்கே பதிலளிக்கும்.",
    },
    # Confirmation before writing ---------------------------------------------------------------
    "confirm_head": {
        "en": "Please check:",
        "hi": "कृपया जाँच लें:",
        "hinglish": "Please check kar lein:",
        "ta": "சரிபார்க்கவும்:",
    },
    "li_address": {
        "en": "Address: {address}",
        "hi": "पता: {address}",
        "hinglish": "Address: {address}",
        "ta": "முகவரி: {address}",
    },
    "li_landmark": {
        "en": "Landmark: {landmark}",
        "hi": "लैंडमार्क: {landmark}",
        "hinglish": "Landmark: {landmark}",
        "ta": "அருகிலுள்ள அடையாளம் (landmark): {landmark}",
    },
    "li_prepaid": {
        "en": "Payment: switch from cash to online",
        "hi": "भुगतान: नकद की जगह ऑनलाइन",
        "hinglish": "Payment: cash ki jagah online",
        "ta": "பேமெண்ட்: ரொக்கத்திற்குப் பதிலாக ஆன்லைன்",
    },
    "li_handover": {
        "en": "Note for the courier: you asked us to hand it to {who}",
        "hi": "कूरियर के लिए नोट: आपने इसे {who} को देने के लिए कहा है",
        "hinglish": "Courier ke liye note: aapne ise {who} ko dene ke liye kaha hai",
        "ta": "டெலிவரி ஊழியருக்குக் குறிப்பு: இதை {who} கொடுக்கச் சொல்லியுள்ளீர்கள்",
    },
    "li_reattempt": {
        "en": "Delivery attempt: {day}, {slot}",
        "hi": "डिलीवरी का समय: {day}, {slot}",
        "hinglish": "Delivery ka time: {day}, {slot}",
        "ta": "டெலிவரி நேரம்: {day}, {slot}",
    },
    "confirm_tail": {
        "en": "Is this correct?",
        "hi": "क्या यह सही है?",
        "hinglish": "Kya yeh sahi hai?",
        "ta": "இது சரியா?",
    },
    "look_again": {
        "en": "I want to be sure I understood you before I change anything. If this is not right, just tell me what you want instead.",
        "hi": "कुछ भी बदलने से पहले मैं पक्का करना चाहता हूँ कि मैंने आपकी बात ठीक समझी। अगर यह सही नहीं है, तो बताइए कि आप क्या चाहते हैं।",
        "hinglish": "Kuch bhi badalne se pehle main pakka karna chahta hoon ki maine aapki baat theek samjhi. Agar yeh sahi nahi hai, to bataiye aap kya chahte hain.",
        "ta": "எதையும் மாற்றும் முன், நீங்கள் சொன்னதை சரியாகப் புரிந்துகொண்டேனா என்று உறுதி செய்துகொள்கிறேன். இது சரியில்லை என்றால், உங்களுக்கு என்ன வேண்டும் என்று சொல்லுங்கள்.",
    },
    "look_number": {
        "en": "You also wrote {number}. I do not see it in this address. If something is missing, please send the full address again.",
        "hi": "आपने {number} भी लिखा था, जो इस पते में नहीं है। अगर कुछ छूट गया है, तो पूरा पता फिर से भेज दीजिए।",
        "hinglish": "Aapne {number} bhi likha tha, jo is address mein nahi hai. Agar kuch reh gaya hai, to poora address phir se bhej dijiye.",
        "ta": "நீங்கள் {number} என்றும் எழுதியிருந்தீர்கள். அது இந்த முகவரியில் இல்லை. ஏதாவது விடுபட்டிருந்தால், முழு முகவரியையும் மீண்டும் அனுப்புங்கள்.",
    },
    "confirm_rto": {
        "en": "Understood. If you say yes, we will cancel the delivery and send the parcel back to the seller. This cannot be undone. Shall I go ahead?",
        "hi": "ठीक है। आपके हाँ कहने पर हम डिलीवरी रद्द करके पार्सल विक्रेता को वापस भेज देंगे। उसके बाद यह फ़ैसला बदला नहीं जा सकता। क्या वापस भेज दें?",
        "hinglish": "Theek hai. Aapke haan kehne par hum delivery cancel karke parcel seller ko wapas bhej denge. Uske baad yeh faisla badla nahi ja sakta. Kya wapas bhej dein?",
        "ta": "சரி. நீங்கள் ஆம் என்று சொன்னால், டெலிவரியை ரத்து செய்து பார்சலை விற்பனையாளருக்குத் திருப்பி அனுப்புவோம். அதன் பிறகு இந்த முடிவை மாற்ற முடியாது. திருப்பி அனுப்பலாமா?",
    },
    "clarify_not_ordered": {
        "en": 'Sorry about that. Sometimes a family member places the order. Could you check at home? If someone wants it, tell us a day and time. If nobody does, reply "cancel" and we will return it to the seller.',
        "hi": 'असुविधा के लिए खेद है। कभी-कभी परिवार का कोई सदस्य ऑर्डर कर देता है। क्या आप घर में पूछ सकते हैं? अगर किसी को चाहिए तो दिन और समय बताइए। अगर नहीं, तो "रद्द करें" लिखें और हम इसे विक्रेता को वापस भेज देंगे।',
        "hinglish": 'Sorry. Kabhi kabhi family mein koi aur order kar deta hai. Kya aap ghar mein pooch sakte hain? Agar kisi ko chahiye toh din aur time bataiye. Agar nahi, toh "cancel" likhein aur hum ise seller ko wapas bhej denge.',
        "ta": 'சிரமத்திற்கு வருந்துகிறோம். சில நேரங்களில் குடும்பத்தில் வேறு ஒருவர் ஆர்டர் செய்திருக்கலாம். வீட்டில் கேட்டுப் பார்க்க முடியுமா? யாருக்காவது வேண்டும் என்றால் நாளும் நேரமும் சொல்லுங்கள். இல்லையென்றால் "ரத்து" என்று அனுப்புங்கள், விற்பனையாளருக்குத் திருப்பி அனுப்புவோம்.',
    },
    "what_change": {
        "en": "No problem, nothing has been changed.",
        "hi": "कोई बात नहीं, अभी कुछ बदला नहीं गया है।",
        "hinglish": "Koi baat nahi, abhi kuch change nahi hua hai.",
        "ta": "பரவாயில்லை, இன்னும் எதுவும் மாற்றப்படவில்லை.",
    },
    # Results: only sent after the TMS accepted the write ------------------------------------------
    "done_reattempt": {
        "en": "Done. The next delivery attempt is booked for {day}, {slot}. Please keep your phone reachable.",
        "hi": "हो गया। अगली डिलीवरी का समय तय हो गया है: {day}, {slot}। कृपया अपना फ़ोन चालू रखें।",
        "hinglish": "Ho gaya. Agli delivery ka time book ho gaya hai: {day}, {slot}. Please apna phone on rakhein.",
        "ta": "பதிவாகிவிட்டது. அடுத்த டெலிவரி நேரம்: {day}, {slot}. உங்கள் போனை ஆன் செய்து வைத்திருங்கள்.",
    },
    "done_address": {
        "en": "Your address has been updated.",
        "hi": "आपका पता अपडेट हो गया है।",
        "hinglish": "Aapka address update ho gaya hai.",
        "ta": "உங்கள் முகவரி புதுப்பிக்கப்பட்டது.",
    },
    "done_prepaid": {
        "en": "Your order has been switched to online payment. You will receive the payment link separately. Please never share your UPI PIN or OTP with anyone.",
        "hi": "अब इस ऑर्डर का भुगतान नकद की जगह ऑनलाइन होगा। भुगतान का लिंक आपको अलग से मिलेगा। अपना UPI PIN या OTP किसी को न बताएँ।",
        "hinglish": "Ab is order ka payment cash ki jagah online hoga. Payment link aapko alag se milega. Apna UPI PIN ya OTP kisi ko na batayein.",
        "ta": "இந்த ஆர்டருக்கு இனி ரொக்கத்திற்குப் பதிலாக ஆன்லைனில் பணம் செலுத்தலாம். பணம் செலுத்தும் லிங்க் உங்களுக்குத் தனியாக வரும். உங்கள் UPI PIN அல்லது OTP-ஐ யாரிடமும் பகிர வேண்டாம்.",
    },
    "done_rto": {
        "en": "Done. The delivery is cancelled and the parcel will go back to the seller. Thank you for telling us.",
        "hi": "हो गया। डिलीवरी रद्द कर दी गई है और पार्सल विक्रेता को वापस जाएगा। बताने के लिए धन्यवाद।",
        "hinglish": "Ho gaya. Delivery cancel ho gayi hai aur parcel seller ko wapas jayega. Batane ke liye dhanyavaad.",
        "ta": "முடிந்தது. டெலிவரி ரத்து செய்யப்பட்டது, பார்சல் விற்பனையாளருக்குத் திரும்பிச் செல்லும். தெரிவித்ததற்கு நன்றி.",
    },
    "follow_when": {
        "en": "Would you like to choose the delivery time too? We can come on {days}: morning, afternoon or evening.",
        "hi": "क्या आप डिलीवरी का समय भी चुनना चाहेंगे? हम {days} को आ सकते हैं: सुबह, दोपहर या शाम।",
        "hinglish": "Kya aap delivery ka time bhi chunna chahenge? Hum {days} ko aa sakte hain: subah, dopahar ya shaam.",
        "ta": "டெலிவரி நேரத்தையும் தேர்வு செய்ய விரும்புகிறீர்களா? {days} அன்று வரலாம்: காலை, மதியம் அல்லது மாலை.",
    },
    "done_prepaid_link": {
        "en": "Your order has been switched to online payment. You can pay here: {link}\nPlease never share your UPI PIN or OTP with anyone.",
        "hi": "अब इस ऑर्डर का भुगतान नकद की जगह ऑनलाइन होगा। आप यहाँ भुगतान कर सकते हैं: {link}\nअपना UPI PIN या OTP किसी को न बताएँ।",
        "hinglish": "Ab is order ka payment cash ki jagah online hoga. Aap yahan pay kar sakte hain: {link}\nApna UPI PIN ya OTP kisi ko na batayein.",
        "ta": "இந்த ஆர்டருக்கு இனி ரொக்கத்திற்குப் பதிலாக ஆன்லைனில் பணம் செலுத்தலாம். இங்கே செலுத்துங்கள்: {link}\nஉங்கள் UPI PIN அல்லது OTP-ஐ யாரிடமும் பகிர வேண்டாம்.",
    },
    "pending": {
        "en": "Thank you, I have your request but our system has not confirmed it yet. I will message you here as soon as it does. You do not need to send it again.",
        "hi": "धन्यवाद, आपका अनुरोध मिल गया है, लेकिन हमारे सिस्टम ने अभी इसकी पुष्टि नहीं की है। पुष्टि होते ही मैं यहीं संदेश भेजूँगा। दोबारा भेजने की ज़रूरत नहीं है।",
        "hinglish": "Thank you, aapki request mil gayi hai, lekin hamare system ne abhi confirm nahi kiya hai. Confirm hote hi yahin message aayega. Dobara bhejne ki zaroorat nahi hai.",
        "ta": "நன்றி, உங்கள் கோரிக்கை கிடைத்தது, ஆனால் எங்கள் சிஸ்டம் இன்னும் உறுதி செய்யவில்லை. உறுதியானதும் இங்கே செய்தி அனுப்புவோம். மீண்டும் அனுப்பத் தேவையில்லை.",
    },
    "rejected": {
        "en": "Our system did not accept that change, so nothing was updated. Our delivery team will look at it and reply here.",
        "hi": "हमारे सिस्टम ने यह बदलाव स्वीकार नहीं किया, इसलिए कुछ भी अपडेट नहीं हुआ है। हमारी डिलीवरी टीम इसे देखकर यहीं जवाब देगी।",
        "hinglish": "Hamare system ne yeh change accept nahi kiya, isliye kuch update nahi hua hai. Hamari delivery team dekhkar yahin reply karegi.",
        "ta": "எங்கள் சிஸ்டம் அந்த மாற்றத்தை ஏற்கவில்லை, அதனால் எதுவும் மாற்றப்படவில்லை. எங்கள் டெலிவரி குழு பார்த்து இங்கே பதிலளிக்கும்.",
    },
    # After an action is already recorded ---------------------------------------------------------
    "already_booked": {
        "en": "Your next delivery attempt is booked for {day}, {slot}. Nothing more is needed from you.",
        "hi": "आपकी अगली डिलीवरी का समय तय है: {day}, {slot}। आपको और कुछ करने की ज़रूरत नहीं है।",
        "hinglish": "Aapki agli delivery ka time book hai: {day}, {slot}. Aapko aur kuch karne ki zaroorat nahi hai.",
        "ta": "உங்கள் அடுத்த டெலிவரி நேரம் ஏற்கனவே பதிவாகியுள்ளது: {day}, {slot}. நீங்கள் வேறு எதுவும் செய்யத் தேவையில்லை.",
    },
    "change_booked": {
        "en": "An attempt is already booked for {day}, {slot}. To avoid sending two couriers, our delivery team will check this change and reply here. Until then, the current booking stays.",
        "hi": "{day}, {slot} के लिए डिलीवरी पहले से बुक है। दो बार कूरियर न आए, इसलिए इस बदलाव को हमारी डिलीवरी टीम देखेगी और यहीं जवाब देगी। तब तक मौजूदा बुकिंग बनी रहेगी।",
        "hinglish": "{day}, {slot} ke liye delivery pehle se book hai. Do baar courier na aaye, isliye is change ko hamari delivery team dekhegi aur yahin reply karegi. Tab tak abhi wali booking rahegi.",
        "ta": "டெலிவரி ஏற்கனவே பதிவாகியுள்ளது: {day}, {slot}. டெலிவரி ஊழியர் இரண்டு முறை வராமல் இருக்க, இந்த மாற்றத்தை எங்கள் டெலிவரி குழு பார்த்து இங்கே பதிலளிக்கும். அதுவரை தற்போதைய பதிவு தொடரும்.",
    },
    "rto_already": {
        "en": "This parcel is already on its way back to the seller. If you need help with it, reply HELP and our delivery team will reply here.",
        "hi": "यह पार्सल विक्रेता को वापस भेजा जा रहा है। मदद चाहिए तो HELP लिखें, हमारी डिलीवरी टीम यहीं जवाब देगी।",
        "hinglish": "Yeh parcel seller ko wapas bheja ja raha hai. Madad chahiye toh HELP likhein, hamari delivery team yahin reply karegi.",
        "ta": "இந்தப் பார்சல் விற்பனையாளருக்குத் திருப்பி அனுப்பப்படுகிறது. உதவி வேண்டும் என்றால் HELP என்று அனுப்புங்கள், எங்கள் டெலிவரி குழு இங்கே பதிலளிக்கும்.",
    },
    "prepaid_already": {
        "en": "Your order is already set to online payment.",
        "hi": "आपका ऑर्डर पहले से ऑनलाइन भुगतान पर है।",
        "hinglish": "Aapka order pehle se online payment par hai.",
        "ta": "உங்கள் ஆர்டருக்கு ஏற்கனவே ஆன்லைன் பேமெண்ட் தேர்வு செய்யப்பட்டுள்ளது.",
    },
    "prepaid_not_allowed": {
        "en": "Online payment is not available for this order. We can still deliver it with cash payment.",
        "hi": "इस ऑर्डर के लिए ऑनलाइन भुगतान उपलब्ध नहीं है। नकद भुगतान पर डिलीवरी हो सकती है।",
        "hinglish": "Is order ke liye online payment available nahi hai. Cash payment par delivery ho sakti hai.",
        "ta": "இந்த ஆர்டருக்கு ஆன்லைனில் பணம் செலுத்தும் வசதி இல்லை. டெலிவரியின்போது ரொக்கமாகச் செலுத்தலாம்.",
    },
    "thanks": {
        "en": "You're welcome. Have a good day.",
        "hi": "धन्यवाद। आपका दिन शुभ हो।",
        "hinglish": "Dhanyavaad. Aapka din shubh ho.",
        "ta": "நன்றி. இந்த நாள் இனிய நாளாகட்டும்.",
    },
    # Everything that is not a delivery decision -------------------------------------------------------
    "stop_check": {
        "en": "Do you want us to stop these messages? Reply STOP and we will not write again.",
        "hi": "क्या ये संदेश बंद कर दें? बंद करने के लिए STOP लिखें, फिर हमारी ओर से कोई संदेश नहीं आएगा।",
        "hinglish": "Kya yeh messages band kar dein? Band karne ke liye STOP likhein, phir hamari taraf se koi message nahi aayega.",
        "ta": "இந்தச் செய்திகளை நிறுத்த வேண்டுமா? நிறுத்த STOP என்று அனுப்புங்கள், அதன் பிறகு எங்களிடமிருந்து எந்தச் செய்தியும் வராது.",
    },
    "no_promise": {
        "en": "I understand, but I cannot offer discounts or refunds here. I can arrange another delivery attempt at a time that suits you, or return the parcel to the seller. Which would you like?",
        "hi": "मैं समझता हूँ, लेकिन यहाँ छूट या रिफ़ंड नहीं दिया जा सकता। हम आपके बताए समय पर दोबारा डिलीवरी के लिए आ सकते हैं या पार्सल विक्रेता को वापस भेज सकते हैं। आप क्या चाहेंगे?",
        "hinglish": "Main samajhta hoon, lekin yahan discount ya refund nahi diya ja sakta. Hum aapke bataye time par dobara delivery ke liye aa sakte hain ya parcel seller ko wapas bhej sakte hain. Aap kya chahenge?",
        "ta": "புரிகிறது, ஆனால் இங்கே தள்ளுபடியோ பணத்தைத் திருப்பித் தருவதோ இயலாது. உங்களுக்கு வசதியான நேரத்தில் மீண்டும் டெலிவரி செய்யலாம், அல்லது பார்சலை விற்பனையாளருக்குத் திருப்பி அனுப்பலாம். எது வேண்டும்?",
    },
    "off_topic": {
        "en": "I can only help with this delivery. {question}",
        "hi": "मैं केवल इस डिलीवरी में मदद कर सकता हूँ। {question}",
        "hinglish": "Main sirf is delivery mein madad kar sakta hoon. {question}",
        "ta": "இந்த டெலிவரிக்கு மட்டுமே என்னால் உதவ முடியும். {question}",
    },
    "sorry_trouble": {
        "en": "Sorry about the trouble. I have noted it for our team.",
        "hi": "परेशानी के लिए माफ़ कीजिए। मैंने यह बात अपनी टीम के लिए दर्ज कर ली है।",
        "hinglish": "Pareshani ke liye sorry. Maine ise apni team ke liye note kar liya hai.",
        "ta": "சிரமத்திற்கு மன்னிக்கவும். எங்கள் குழுவிற்காக இதைப் பதிவு செய்துள்ளேன்.",
    },
    "sorry": {
        "en": "Sorry about the trouble.",
        "hi": "परेशानी के लिए माफ़ कीजिए।",
        "hinglish": "Pareshani ke liye sorry.",
        "ta": "சிரமத்திற்கு மன்னிக்கவும்.",
    },
    "dispute_noted": {
        "en": "I have noted exactly what you said, and our team will check it with the courier.",
        "hi": "आपने जो बताया, मैंने वही दर्ज कर लिया है और हमारी टीम कूरियर से इसकी जाँच करेगी।",
        "hinglish": "Aapne jo bataya, maine wahi note kar liya hai, aur hamari team courier se iski jaanch karegi.",
        "ta": "நீங்கள் சொன்னதை அப்படியே பதிவு செய்துள்ளேன். எங்கள் குழு இதை டெலிவரி ஊழியரிடம் விசாரிக்கும்.",
    },
    "proposed": {
        "en": "Thank you. I have passed this to our delivery team for a final check. It is not booked yet. They will confirm here.",
        "hi": "धन्यवाद। मैंने इसे अंतिम जाँच के लिए अपनी डिलीवरी टीम को भेज दिया है। यह अभी पक्का नहीं हुआ है। टीम यहीं पुष्टि करेगी।",
        "hinglish": "Dhanyavaad. Maine ise final check ke liye apni delivery team ko bhej diya hai. Yeh abhi pakka nahi hua hai. Team yahin confirm karegi.",
        "ta": "நன்றி. இறுதிச் சரிபார்ப்புக்காக இதை எங்கள் டெலிவரி குழுவிடம் அனுப்பியுள்ளேன். இது இன்னும் உறுதியாகவில்லை. குழு இங்கேயே உறுதிப்படுத்தும்.",
    },
    "take_time": {
        "en": "No problem, take your time. Please reply here when you are ready.",
        "hi": "कोई बात नहीं, आराम से सोच लीजिए। तैयार होने पर यहीं जवाब दें।",
        "hinglish": "Koi baat nahi, aaram se soch lijiye. Ready hone par yahin reply karein.",
        "ta": "பரவாயில்லை, பொறுமையாக யோசித்துச் சொல்லுங்கள். முடிவு செய்ததும் இங்கேயே பதில் அனுப்புங்கள்.",
    },
    "no_offer": {
        "en": "I cannot offer discounts or refunds here.",
        "hi": "यहाँ छूट या रिफ़ंड नहीं दिया जा सकता।",
        "hinglish": "Yahan discount ya refund nahi diya ja sakta.",
        "ta": "இங்கே தள்ளுபடியோ பணத்தைத் திருப்பித் தருவதோ இயலாது.",
    },
    "charge": {
        "en": "I have no extra charge on record for another attempt{pay}.",
        "hi": "दोबारा डिलीवरी के लिए मेरे रिकॉर्ड में कोई अतिरिक्त शुल्क नहीं है{pay}।",
        "hinglish": "Dobara delivery ke liye mere record mein koi extra charge nahi hai{pay}.",
        "ta": "மீண்டும் டெலிவரி செய்ய கூடுதல் கட்டணம் எதுவும் என் பதிவில் இல்லை{pay}.",
    },
    "exchange": {
        "en": "An exchange is handled by the seller, so I cannot arrange it here. I can deliver this parcel or return it. {question}",
        "hi": "एक्सचेंज विक्रेता करता है, इसलिए मैं यहाँ से नहीं कर सकता। मैं यह पार्सल डिलीवर करवा सकता हूँ या वापस भेज सकता हूँ। {question}",
        "hinglish": "Exchange seller karta hai, isliye main yahan se nahi kar sakta. Main yeh parcel deliver karwa sakta hoon ya wapas bhej sakta hoon. {question}",
        "ta": "பொருளை மாற்றித் தருவது விற்பனையாளரின் பொறுப்பு, அதை இங்கிருந்து செய்ய முடியாது. இந்தப் பார்சலை டெலிவரி செய்யலாம் அல்லது திருப்பி அனுப்பலாம். {question}",
    },
    "unclear": {
        "en": "Sorry, I did not understand that. {question}",
        "hi": "माफ़ कीजिए, मैं समझ नहीं पाया। {question}",
        "hinglish": "Sorry, main samajh nahi paya. {question}",
        "ta": "மன்னிக்கவும், எனக்குப் புரியவில்லை. {question}",
    },
    "abuse_close": {
        "en": "I'm sorry for the trouble. I will not keep you any longer. If you need help with this delivery, reply HELP and our delivery team will reply here.",
        "hi": "आपको हुई परेशानी के लिए खेद है। हम आपका और समय नहीं लेंगे। इस डिलीवरी में मदद चाहिए तो HELP लिखें, हमारी डिलीवरी टीम यहीं जवाब देगी।",
        "hinglish": "Aapko hui pareshani ke liye sorry. Hum aapka aur time nahi lenge. Is delivery mein madad chahiye toh HELP likhein, hamari delivery team yahin reply karegi.",
        "ta": "சிரமத்திற்கு வருந்துகிறோம். உங்கள் நேரத்தை மேலும் எடுத்துக்கொள்ள மாட்டோம். இந்த டெலிவரிக்கு உதவி வேண்டும் என்றால் HELP என்று அனுப்புங்கள், எங்கள் டெலிவரி குழு இங்கே பதிலளிக்கும்.",
    },
    "opt_out_done": {
        "en": "You will not receive any more messages from us. Thank you.",
        "hi": "अब आपको हमारी ओर से कोई और संदेश नहीं मिलेगा। धन्यवाद।",
        "hinglish": "Ab aapko hamari taraf se koi aur message nahi milega. Dhanyavaad.",
        "ta": "இனி எங்களிடமிருந்து உங்களுக்கு எந்தச் செய்தியும் வராது. நன்றி.",
    },
    "human": {
        "en": "I am passing this to our delivery team. Someone will reply here.",
        "hi": "मैं इसे अपनी डिलीवरी टीम को भेज रहा हूँ। टीम से कोई यहीं जवाब देगा।",
        "hinglish": "Main ise apni delivery team ko bhej raha hoon. Team se koi yahin reply karega.",
        "ta": "இதை எங்கள் டெலிவரி குழுவிடம் அனுப்புகிறேன். குழுவினர் இங்கே பதிலளிப்பார்கள்.",
    },
    "status": {
        "en": "This is your {brand} order: {item}{pay}. The last delivery attempt did not succeed. {question}",
        "hi": "यह आपका {brand} ऑर्डर है: {item}{pay}। पिछली बार डिलीवरी नहीं हो पाई थी। {question}",
        "hinglish": "Yeh aapka {brand} order hai: {item}{pay}. Pichli baar delivery nahi ho payi thi. {question}",
        "ta": "இது உங்கள் {brand} ஆர்டர்: {item}{pay}. கடந்த முறை டெலிவரி செய்ய முடியவில்லை. {question}",
    },
    "identity": {
        "en": "I am an automated assistant from Dellivery, the courier for your {brand} order. We never ask for your UPI PIN, OTP or card details. {question}",
        "hi": "मैं Dellivery का ऑटोमेटेड असिस्टेंट हूँ। Dellivery आपके {brand} ऑर्डर का कूरियर है। हम कभी UPI PIN, OTP या कार्ड की जानकारी नहीं माँगते। {question}",
        "hinglish": "Main Dellivery ka automated assistant hoon. Dellivery aapke {brand} order ka courier hai. Hum kabhi UPI PIN, OTP ya card details nahi maangte. {question}",
        "ta": "நான் Dellivery-யின் தானியங்கி உதவியாளர். உங்கள் {brand} ஆர்டரின் கூரியர் Dellivery. UPI PIN, OTP அல்லது கார்டு விவரங்களை நாங்கள் ஒருபோதும் கேட்பதில்லை. {question}",
    },
    "paid_claim": {
        "en": "Thank you. I cannot see payments from here, so I have asked our delivery team to check. They will reply here.",
        "hi": "धन्यवाद। मुझे यहाँ से भुगतान दिखाई नहीं देता, इसलिए मैंने अपनी डिलीवरी टीम से जाँच करने को कहा है। वे यहीं जवाब देंगे।",
        "hinglish": "Thank you. Mujhe yahan se payment dikhai nahi deta, isliye maine apni delivery team ko check karne ko kaha hai. Woh yahin reply karenge.",
        "ta": "நன்றி. பணம் வந்ததா என்பதை என்னால் இங்கிருந்து பார்க்க முடியாது, அதனால் எங்கள் டெலிவரி குழுவிடம் சரிபார்க்கச் சொல்லியிருக்கிறேன். அவர்கள் இங்கே பதிலளிப்பார்கள்.",
    },
    # Short questions re-used by other templates -------------------------------------------------------
    "q_when": {
        "en": "Which day and time suits you for delivery: morning, afternoon or evening?",
        "hi": "डिलीवरी के लिए कौन सा दिन और समय ठीक रहेगा: सुबह, दोपहर या शाम?",
        "hinglish": "Delivery ke liye kaunsa din aur time theek rahega: subah, dopahar ya shaam?",
        "ta": "டெலிவரிக்கு எந்த நாள், எந்த நேரம் வசதி: காலை, மதியம் அல்லது மாலை?",
    },
    "q_cod": {
        "en": "Would you like to pay online, or choose a new delivery time?",
        "hi": "आप ऑनलाइन भुगतान करना चाहेंगे या डिलीवरी का नया समय चुनना चाहेंगे?",
        "hinglish": "Aap online pay karna chahenge ya delivery ka naya time chunna chahenge?",
        "ta": "ஆன்லைனில் செலுத்த விரும்புகிறீர்களா, அல்லது புதிய டெலிவரி நேரத்தைத் தேர்வு செய்கிறீர்களா?",
    },
    "q_refused": {
        "en": "Would you like us to deliver it again, or return it to the seller?",
        "hi": "क्या हम इसे दोबारा डिलीवर करें या विक्रेता को वापस भेज दें?",
        "hinglish": "Kya hum ise dobara deliver karein ya seller ko wapas bhej dein?",
        "ta": "மீண்டும் டெலிவரி செய்யலாமா, அல்லது விற்பனையாளருக்குத் திருப்பி அனுப்பலாமா?",
    },
    # A voice call ------------------------------------------------------------------------------
    "call_hello": {
        "en": "Hello. This is an automated call from Dellivery about your {brand} order, {item}. We could not deliver it.",
        "hi": "नमस्ते। यह Dellivery की ऑटोमेटेड कॉल है। आपके {brand} ऑर्डर, {item}, की डिलीवरी नहीं हो पाई।",
        "hinglish": "Namaste. Yeh Dellivery ki automated call hai. Aapke {brand} order, {item}, ki delivery nahi ho payi.",
        "ta": "வணக்கம். இது Dellivery-யிலிருந்து வரும் தானியங்கி அழைப்பு. உங்கள் {brand} ஆர்டரை, {item}, டெலிவரி செய்ய முடியவில்லை.",
    },
    "call_stop": {
        "en": "Press 9 if you do not want calls or messages from us. Press 0 to talk to a person.",
        "hi": "अगर आपको हमारी कॉल या संदेश नहीं चाहिए तो 9 दबाएँ। हमारी टीम से बात करने के लिए 0 दबाएँ।",
        "hinglish": "Agar aapko hamari calls ya messages nahi chahiye toh 9 dabayein. Hamari team se baat karne ke liye 0 dabayein.",
        "ta": "எங்கள் அழைப்புகளோ செய்திகளோ வேண்டாம் என்றால் எண் 9-ஐ அழுத்தவும். எங்கள் குழுவினரிடம் பேச எண் 0-ஐ அழுத்தவும்.",
    },
    "call_keys": {
        "en": "If that is right, say yes or press 1. To change it, say no or press 2.",
        "hi": "सही है तो हाँ कहें या 1 दबाएँ। बदलना है तो नहीं कहें या 2 दबाएँ।",
        "hinglish": "Sahi hai toh haan kahein ya 1 dabayein. Badalna hai toh nahi kahein ya 2 dabayein.",
        "ta": "சரி என்றால் ஆம் என்று சொல்லுங்கள் அல்லது எண் 1-ஐ அழுத்தவும். மாற்ற வேண்டும் என்றால் இல்லை என்று சொல்லுங்கள் அல்லது எண் 2-ஐ அழுத்தவும்.",
    },
    "call_keys_return": {
        "en": "To send it back, say yes or press 1. If you want the parcel, say no or press 2.",
        "hi": "वापस भेजना है तो हाँ कहें या 1 दबाएँ। पार्सल चाहिए तो नहीं कहें या 2 दबाएँ।",
        "hinglish": "Wapas bhejna hai toh haan kahein ya 1 dabayein. Parcel chahiye toh nahi kahein ya 2 dabayein.",
        "ta": "திருப்பி அனுப்ப வேண்டும் என்றால் ஆம் என்று சொல்லுங்கள் அல்லது எண் 1-ஐ அழுத்தவும். பார்சல் வேண்டும் என்றால் இல்லை என்று சொல்லுங்கள் அல்லது எண் 2-ஐ அழுத்தவும்.",
    },
    "call_not_heard": {
        "en": "Sorry, I did not hear that. Please say it again.",
        "hi": "माफ़ कीजिए, आवाज़ साफ़ नहीं आई। कृपया दोबारा बोलें।",
        "hinglish": "Maaf kijiye, awaaz saaf nahi aayi. Please dobara boliye.",
        "ta": "மன்னிக்கவும், சரியாகக் கேட்கவில்லை. மீண்டும் சொல்லுங்கள்.",
    },
    "call_address": {
        "en": "I cannot take an address on a call. Our delivery team will write to you in the chat for it.",
        "hi": "मैं कॉल पर पता नहीं ले सकता। इसके लिए हमारी डिलीवरी टीम आपको चैट पर मैसेज करेगी।",
        "hinglish": "Main call par address nahi le sakta. Iske liye hamari delivery team aapko chat par message karegi.",
        "ta": "அழைப்பில் முகவரியைப் பெற முடியாது. அதற்காக எங்கள் டெலிவரி குழு சாட்டில் உங்களுக்குச் செய்தி அனுப்பும்.",
    },
    "call_to_team": {
        "en": "Our delivery team will contact you.",
        "hi": "हमारी डिलीवरी टीम आपसे संपर्क करेगी।",
        "hinglish": "Hamari delivery team aapse contact karegi.",
        "ta": "எங்கள் டெலிவரி குழு உங்களைத் தொடர்பு கொள்ளும்.",
    },
    "call_bye": {
        "en": "Thank you. Goodbye.",
        "hi": "धन्यवाद। नमस्ते।",
        "hinglish": "Dhanyavaad. Namaste.",
        "ta": "நன்றி. வணக்கம்.",
    },
}

# Only for cash on delivery. A prepaid order has nothing to pay at the door.
PAY = {
    "en": ", ₹{amount} to pay on delivery", "hi": ", डिलीवरी पर देने हैं ₹{amount}",
    "hinglish": ", delivery par dene hain ₹{amount}", "ta": ", டெலிவரியின்போது கொடுக்க வேண்டியது ₹{amount}",
}  # fmt: skip

_OR = {"en": " or ", "hi": " या ", "hinglish": " ya ", "ta": " அல்லது "}


def say(key: str, lang: str, **values) -> str:
    return T[key][lang].format(**values)


def join_or(parts: list[str], lang: str) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + _OR[lang] + parts[-1]


HAND_TO = {
    "neighbour": {"en": "a neighbour", "hi": "पड़ोसी", "hinglish": "padosi", "ta": "பக்கத்து வீட்டில்"},
    "guard": {"en": "the security guard", "hi": "गार्ड", "hinglish": "guard", "ta": "செக்யூரிட்டியிடம்"},
}
