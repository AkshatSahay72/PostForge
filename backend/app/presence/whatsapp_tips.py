from app.renderer.schemas import LanguageCode

WHATSAPP_TIPS: dict[LanguageCode, list[dict[str, str]]] = {
    "en": [
        {
            "title": "Set up WhatsApp Business Catalog",
            "tip": "Add 8-10 best-selling items with clear prices so buyers can browse without calling.",
        },
        {
            "title": "Use Broadcast Lists (Not Groups)",
            "tip": "Send new-stock alerts to saved customers via Broadcast so replies stay private.",
        },
        {
            "title": "Label Every Chat",
            "tip": "Use WhatsApp Labels like 'New Inquiry', 'Order Confirmed', and 'Repeat Buyer' to follow up fast.",
        },
        {
            "title": "Best WhatsApp Status Times",
            "tip": "Post your PostForge image on Status between 9-11 AM and 6-8 PM when local buyers check their phones.",
        },
    ],
    "hinglish": [
        {
            "title": "WhatsApp Business Catalog Banayein",
            "tip": "Apne 8-10 best products photo aur rate ke saath Catalog me daalein taaki customer turant dekh sakein.",
        },
        {
            "title": "Broadcast List Use Karein (Group Nahi)",
            "tip": "Naye stock ki photo Broadcast se bhejein — har customer ko personal message jaisa lagega.",
        },
        {
            "title": "Chats Par Labels Lagayein",
            "tip": "'New Inquiry', 'Order Done' aur 'Regular Customer' labels se follow-up aasan hota hai.",
        },
        {
            "title": "Status Dalne Ka Best Time",
            "tip": "Subah 9-11 baje aur shaam 6-8 baje WhatsApp Status lagayein, tab sabse zyada log dekhte hain.",
        },
    ],
    "hi": [
        {
            "title": "व्हाट्सएप बिज़नेस कैटलॉग बनाएं",
            "tip": "अपने 8-10 मुख्य प्रोडक्ट फोटो और कीमत के साथ कैटलॉग में जोड़ें।",
        },
        {
            "title": "ब्रॉडकास्ट लिस्ट का उपयोग करें",
            "tip": "नए स्टॉक की जानकारी ग्रुप की जगह ब्रॉडकास्ट से भेजें ताकि हर ग्राहक को निजी संदेश मिले।",
        },
        {
            "title": "ग्राहकों की चैट पर लेबल लगाएं",
            "tip": "'नया ऑर्डर' और 'पक्का ग्राहक' जैसे लेबल लगाकर समय पर फॉलो-अप करें।",
        },
        {
            "title": "स्टेटस लगाने का सही समय",
            "tip": "सुबह 9-11 बजे और शाम 6-8 बजे व्हाट्सएप स्टेटस लगाएं।",
        },
    ],
    "pa": [
        {
            "title": "ਵਟਸਐਪ ਬਿਜ਼ਨਸ ਕੈਟਾਲਾਗ ਬਣਾਓ",
            "tip": "ਆਪਣੇ 8-10 ਵਧੀਆ ਪ੍ਰੋਡਕਟ ਫੋਟੋ ਅਤੇ ਰੇਟ ਸਮੇਤ ਕੈਟਾਲਾਗ ਵਿੱਚ ਪਾਓ।",
        },
        {
            "title": "ਬ੍ਰੌਡਕਾਸਟ ਲਿਸਟ ਵਰਤੋ (ਗਰੁੱਪ ਨਹੀਂ)",
            "tip": "ਨਵੇਂ ਸਟਾਕ ਦੀ ਫੋਟੋ ਬ੍ਰੌਡਕਾਸਟ ਰਾਹੀਂ ਭੇਜੋ ਤਾਂ ਜੋ ਹਰ ਗਾਹਕ ਨੂੰ ਨਿੱਜੀ ਸੁਨੇਹਾ ਲੱਗੇ।",
        },
        {
            "title": "ਗਾਹਕਾਂ ਦੀਆਂ ਚੈਟਾਂ 'ਤੇ ਲੇਬਲ ਲਗਾਓ",
            "tip": "'ਨਵਾਂ ਆਰਡਰ' ਅਤੇ 'ਪੱਕਾ ਗਾਹਕ' ਲੇਬਲ ਨਾਲ ਫਾਲੋ-ਅੱਪ ਸੌਖਾ ਹੁੰਦਾ ਹੈ।",
        },
        {
            "title": "ਸਟੇਟਸ ਪਾਉਣ ਦਾ ਵਧੀਆ ਸਮਾਂ",
            "tip": "ਸਵੇਰੇ 9-11 ਵਜੇ ਅਤੇ ਸ਼ਾਮ 6-8 ਵਜੇ ਵਟਸਐਪ ਸਟੇਟਸ ਲਗਾਓ।",
        },
    ],
}


def get_whatsapp_tips(language: LanguageCode) -> list[dict[str, str]]:
    return WHATSAPP_TIPS.get(language, WHATSAPP_TIPS["en"])
