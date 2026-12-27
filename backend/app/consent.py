"""Is this reply a plain yes, and nothing else?

The whole reply has to be made of complete agreeing phrases, in order. A list of allowed words is not enough:
"I don't want my order to return" and "OK, is my order cancelled" are built from the same words as a yes.
Whatever does not fit is not refused, it is asked again. A return cannot be undone, so its grammar is the shorter one.
"""

import re

from . import nlu

_YES = r"""yes+|ha[ouv]|हओ|हौ|हव|हाव|சரி(?:ப்பா|ம்மா|ண்ணா|டா|ங்கப்பா)|seri ?(?:pa|ppa|ma|mma|da)|confrim(?:ed)?|conf[ir]+m|ha+n? barobar(?: (?:hai|h|he))?|barobar(?: (?:hai|h|he))?|बरोबर(?: है)?|இது (?:ஓகே|சரி)|idhu (?:ok|seri|sari)|s|final|fix(?:ed)?|yes indeed|indeed|फाइनल|फिक्स|ஃபிக்ஸ்|ஃபைனல்|bas ho gaya|(?:chalo|चलो) (?:done|ok|theek|thik|ठीक)(?: (?:hai|है))?|ठीक बा|theek ba|exactly|spot on|precisely|that'll do(?: nicely)?|हा|हँ|हं|(?:हा |हां )?(?:सहि|सही|ठीक|पक्का) (?:है|हैं|हे)|एकदम|पक्का रहा|சறி|ஆமாங்ணா|சரிங்ணா|aamangna|yea|yeah|yep|yup|yas|ys|y|ok+|okay|okey|okie|oky|k|correct|right|sure(?: thing)?|confirm(?:ed)?|done|perfect|fine|great|cool|super|alright|all right|absolutely
|definitely|of course|agreed|noted|proceed|go ahead|haa+n?|ha|han|hn|hanji|haanji|hnji|ji|sahi|theek|thik|tik|bilkul|pakka|zaroor|zarur|jaroor|badhiya|chalega|ya+|final
|aama+|ama|aamaam|aamam|aamanga|amanga|seri|sari|seringa|kandippa|done hai|1000? ?(?:%|percent)(?: sure)?|yes it is|डन|டன்|फाइनल|फ़ाइनल|ஃபைனல்|பைனல்|i (?:confirm|agree|understand|know)|i am sure|i'?m sure
|(?:toh?|तो) (?:theek|thik|sahi|ठीक|सही)(?: (?:hai|h|है))?|हां|हा|जी|सही|ठीक|बिल्कुल|बिलकुल|हांजी|पक्का|ओके|चलेगा|कन्फर्म|जरूर|बढिया|ஆம்|ஆமா|ஆமாம்|ஆமாங்க|சரி|சரிங்க|அவசியம்|अवश्य|उचित|यही उचित रहेगा|उचित (?:है|रहेगा)|ஓகே|அதே தான்|அதான்|அதேதாங்க|adhaan|adhan|athaan|ஆமா(?:ப்பா|ம்மா|ண்ணா|ங்கப்பா|டா)|aama ?(?:pa|ppa|ma|mma|nga)|அதே|அதேதான்|அது தான்|அதுதான்|தாங்க|தான்|கரெக்ட்|கரெக்டு|கரெக்டா(?: இருக்கு)?|கன்ஃபா?ர்ம்|கன்பா?ர்ம்|கண்டிப்பா|கண்டிப்பாக|நல்லது"""
_FITS = r"""(?:(?:haan |haa |now |ab |अब )?(?:it is |it's |its |that is |that's )?(?:ab|now|अब|இப்ப|இப்போ) (?:it is |it's |its )?(?:sahi|theek|thik|ok|okay|correct|right|fine|सही|ठीक|சரி|கரெக்ட்(?:டு)?)(?: (?:hai|h|he|है|ho gaya|हो गया))?)|(?:it is|it's|its|that is|that's|thats|this is|that time is|this time is|everything is) (?:correct|right|fine|ok|okay|perfect|confirmed)
|(?:ekdum |bilkul |yahi |ye |yeh )?(?:sahi|theek|thik|tik|ok|pakka|final|confirm|fine|correct) (?:hai|h|he|rahega)|(?:एकदम |बिल्कुल |यही |यह |ये )?(?:सही|ठीक|पक्का) (?:है|रहेगा)|ekdum sahi|एकदम सही
|sariya iru\w+|சரியா(?:க)? இருக்கு|சரிதான்|சரி தான்"""
_POLITE = r"""(?:ok(?:ay)? |to |toh |तो )?(?:phir|fir|फिर)(?: to| toh| तो)?|then|in that case|appad[iy]+nn?a|appo|அப்படின்னா|அப்படினா|அப்போ|अच्छा तो|(?:accha|acha|achha|अच्छा) (?:wo|woh|वो)|oh that|मैडम|मैम|मेम|மேடம்|சாமி|saami|samy|जनाब|janaab|janab|huzoor|தேங்க்ஸ்|தேங்க்யூ|थैंक्स|थैंक यू|थैंक्यू|(?:bhagwan|bhagvan|ishwar|allah|rab) (?:aapka |aap ka |tumhara |apka )?bhala kare?|(?:भगवान|ईश्वर|अल्लाह|रब) (?:आपका |तुम्हारा )?भला करे|நல்லா இருங்க|நல்லா இருப்பா|nalla irunga|(?:do not|don't|dont) worry|no worries|(?:tension|chinta|fikar) (?:mat|na) (?:lo|karo|lijiye|kijiye|karna)|(?:चिंता|टेंशन|फिक्र) (?:मत|ना) (?:करो|लो|कीजिए|लीजिए)|கவலைப்படாதீங்க|hmm+|hm|हम्म|हूं|ஹ்ம்|please|kindly|mm+|(?:khush|sukhi) raho|jeet?e raho|god bless(?: you)?|bahut(?: bahut)?|dhanyavaad|dhanyawaad|nga|pls|plz|sir|madam|ma'?am|mam|beta|beti|babu|yaar|didi|akka|thambi|tambi|bhaisaab|achha|acha|accha|bro|bhai|bhaiya|boss|anna|bhaiyya|sar|thanks|thank you|thank u|thx|so much|a lot|very much|dhanyavad|dhanyawad|shukriya|da
|भाई|भइया|भई|जीते रहो|खुश रहो|बहुत(?: बहुत)?|ராசா|கண்ணு|செல்லம்|ணா|ங்க|ரொம்ப(?: சந்தோஷம்| நன்றி)?|भैया|दीदी|बेटा|यार|अच्छा|அண்ணா|தம்பி|அக்கா|பா|ம்+|ம்ம்|धन्यवाद|शुक्रिया|कृपया|प्लीज|सर|நன்றி|தயவுசெய்து|சார்"""
_DO = r"""(?:yahi|yehi|wahi|यही|वही) (?:kar ?do|kar dijiye|karo|कर (?:दो|दीजिए|दीजिये)|करो)|appadiye (?:pannunga|panunga|podunga|seiyunga)|அப்படியே (?:பண்ணுங்க|பண்ணிடுங்க|செய்யுங்க|செய்யுங்கள்|போடுங்க|போட்டுடுங்க|வெச்சுடுங்க)|(?:yahi |wahi |यही |वही )?(?:rakhiye|rakho|rakh do|रखिए|रखिये|रखो|रख (?:दो|दीजिए))|do it|do that|do so|do the needful|go ahead with (?:it|this|that)|(?:kar|kr) ?(?:do|dijiye|dijie|dijiyega|dena|dein)|karo|kardo|krdo|kariye|kijiye
|(?:samajh|समझ) (?:gaya|gayi|गया|गई)|pannunga|panunga|pannidunga|pannalam|panlam|कर (?:दो|दीजिए|दीजिये|दीजिएगा|देना|दें)|करो|करें|कीजिए|பண்ணுங்க|பண்ணுங்கள்|பண்ணிடுங்க|பண்ணலாம்|செய்யுங்கள்|செய்யவும்|செய்யலாம்"""
# Said to a booking, an address or a payment link. To "shall I send it back?" most of these mean the opposite.
_YES_SEND = r"""(?:yes|haan|ha|haa|ji haan|हां|जी हां|हां जी|haan ji|aama|ama|ஆமா|ஆம்) (?:please )?(?:send(?: it)?|bhej ?do|bhejo|bhej dijiye|bhej dena|भेज (?:दो|दीजिए|दीजिये)|भेजो|அனுப்புங்க|அனுப்புங்கள்|anuppunga)"""
_WHO = "(?:i|we|someone|somebody|my (?:mother|father|wife|husband|mom|mum|dad|son|daughter|brother|sister|family))"
_GOOD = r"""confirm the|(?:ellam|ellaam|yellam|எல்லாம்|எல்லாமே) (?:correct|crct|seri|sari|ok|சரி|கரெக்ட்|கரெக்டு|ஓகே)(?:யா இருக்கு)?|all (?:is )?(?:correct|right|fine|ok)|(?:(?:உறுதி|கன்ஃபர்ம்|confirm|urudhi) )(?:பண்ணுங்க|பண்ணிடுங்க|செய்யுங்க|செய்யுங்கள்|pannunga|pannidunga)|சேமி(?:ங்க|யுங்கள்|ச்சுடுங்க|த்துவிடுங்கள்)|(?:ipo|ippo|ipa|ippa|இப்போ|இப்ப) (?:correct|crct|seri|sari|ok|சரி|கரெக்ட்|கரெக்டு)|(?:ok |okay |very |all )?good(?: then)?|(?:ok|okay|theek) (?:to|toh) done|(?:ab |अब )?(?:sab|सब) (?:theek|thik|sahi|ok|ठीक|सही)(?: (?:hai|h|है))?|(?:save|note|सेव|नोट) (?:kar ?do|kar dijiye|karo|kar lo|pannunga|pannidunga|कर दो|कर दीजिए|कर लो|करो)|சேவ் (?:பண்ணுங்க|பண்ணிடுங்க)|(?:yahi|yehi|yeh|ye|यही|यह|ये) (?:sahi|theek|thik|सही|ठीक)|adhe(?:y| dhan| thaan| than)?|(?:சரியான|கரெக்டான) (?:முகவரி|அட்ரஸ்|நேரம்|டைம்)(?: தான்)?|(?:phir|fir|फिर|to phir|toh phir|तो फिर) (?:theek|thik|sahi|ठीक|सही)(?: (?:hai|h|है))?|(?:appo|appa|apo|அப்போ|அப்ப) (?:sari|seri|ok|சரி|ஓகே)|(?:ok|okay|fine|theek hai|thik hai|thik h|theek h|ठीक है|ठीक) (?:then|phir|fir|फिर)|go|அதுவே (?:போதும்|சரி|ஓகே)|adhuve (?:podhum|pothum|seri|sari|ok)|(?:wahi|वही) (?:theek|thik|sahi|ठीक|सही)(?: (?:hai|rahega|है|रहेगा))?|(?:that's|that is|thats) enough|that will do|(?:likh|note kar|note) (?:lo|lijiye|lijie|do|dijiye|lena)|(?:लिख|नोट कर) (?:लो|लीजिए|लीजिये|दो|दीजिए|लेना)|(?:எழுதிக்கோங்க|எழுதிக்கங்க|குறிச்சுக்கோங்க|குறிச்சுக்கங்க)|(?:note|write) (?:it|that|this)(?: down)?|(?:mm+|hmm+|ம்+ம்?|ம்ம்) (?:அனுப்புங்க(?:ள்)?|வாங்க|பண்ணுங்க|anuppunga|vaanga|pannunga)|(?:sahi|सही) (?:samjhe|samjha|samjhi|समझे|समझा|समझी)(?: (?:aap|ho|hain|आप|हो|हैं))?|(?:yahi|yehi|यही) (?:chahiye|चाहिए|चाहिये)|you (?:got|have) it(?: right)?|that'?s it|that is it|(?:that|it|this) (?:would|will) be (?:wonderful|great|perfect|good|nice|lovely|fine|ideal)|(?:that's|thats|that is|it's|its) (?:the|my) (?:right |correct )?(?:one|address)|that one|the same one|(?:please )?(?:update|save|change|correct) it|(?:please )?update(?: (?:kar ?do|karo|kar dijiye))?|(?:yahi|wahi|यही|वही) (?:address |pata |पता )?(?:hai|h|है)|go ahead and (?:book|confirm|do|update|proceed(?: with)?)(?: (?:it|that|this))?|(?:yahi|wahi|yehi|यही|वही)(?: (?:hi|time|slot|din|sahi|theek|ठीक|सही))?(?: (?:hai|h|है))?|same(?: (?:only|time|day))?|good|sounds good|looks good|all good|sounds good to me|good for me|fine by me|fine with me|works for me|(?:that|this|it) works(?: for me)?|(?:i am|i'm) (?:ok|okay|fine) with (?:it|this|that)
|fix it|(?:அவகிட்ட|அவர்கிட்ட|அவங்ககிட்ட|அவன்கிட்ட|avakitta|avarkitta|avangakitta) (?:குடுங்க|குடுத்துடுங்க|கொடுங்க|kudunga|kuduthudunga)|suits me|(?:that|it) suits me|not a problem(?: at all)?|book|1000? (?:yes|sure)|go for it|confirm it|proceed with it|lock it(?: in)?|lock (?:kar ?do|kar dijiye|karo|pannunga)|लॉक कर (?:दो|दीजिए|दीजिये)|yes that too|that too|sounds right|confirm (?:kar ?do|karo|kar dijiye|pannunga|pannidunga)|कन्फर्म कर (?:दो|दीजिए|दीजिये)"""
_COME = rf"""(?:aur |और )?(?:is baar|iss baar|इस बार) (?:(?:pakka|zaroor|pakke se|पक्का|जरूर) )?(?:aa jana|aana|aa jaana|आ जाना|आना|आ जाइए|आ जाइएगा)|(?:and |but )?this time (?:please |pls |actually |really |surely |pakka )*(?:do )?come|(?:and )?(?:please |pls )?(?:actually|really|surely|definitely) come(?: this time)?|book|book it|book the slot|confirm (?:this|the booking|the slot|my slot)|proceed with this|(?:i )?(?:do )?want it|need it|book (?:kar ?do|karo|kar dijiye|pannunga|pannidunga)|बुक कर (?:दो|दीजिए|दीजिये)
|(?:you can |u can |do )?(?:deliver|bring|send|come)(?: it| the parcel)?|see you(?: then)?|milte hain|make sure (?:he|you) comes?|(?:ho|हो) (?:jayega|jaega|जाएगा|जायेगा)|(?:that time is )?ok for me
|(?:le aa?|de ja|le ke aa?|lekar aa?|bhej|bhijwa|pahu[n]?cha) ?(?:o|iye|iyega|na|dijiye|dijiyega|do|dena)|(?:ले आ|दे जा|लेकर आ|भेज|भिजवा|पहुंचा) ?(?:ओ|ो|इए|इये|िए|िये|इएगा|िएगा|ना|दो|दीजिए|दीजिये|दीजिएगा|देना)|வர ?சொல்லு|vara ?sollu|de ?do|de dena|de dijiye|de dijiyega|de jana|de jaiye|(?:दे|भिजवा) (?:दो|दें|दीजिए|दीजिये|दीजिएगा|देना|जाना|जाइए|जाइएगा)|kudunga|kuduthudunga|kudutt?hudunga|podunga|குடுங்க|குடுத்துடுங்க|கொடுங்க|கொடுங்கள்|குடுத்துருங்க|போடுங்க|போட்டுடுங்க
|pakda (?:dena|do|dijiye)|पकड़ा (?:देना|दो|दीजिए)|(?:भेजवा) (?:दो|दें|दीजिए|दीजिएगा)|(?:வர )?சொல்லுங்க|(?:வர )?சொல்லிடுங்க|vara sollunga
|(?:bhej|bhijwa|bhejwa) ?do|bhejo|(?:bhej|bhijwa|bhejwa) dijiye|(?:bhej|bhijwa|bhejwa) dena|aa jao|aa jana|aa jaiye|aa jaiyega|aana|aao|aaiye|le aao|le aana|(?:भेज|भिजवा) (?:दो|दीजिए|दीजिये|देना)|भेजो|भेजें|भिजवाएं|आ (?:जाओ|जाना|जाइए|जाइएगा)|आना|आइए|ले आओ
|அனுப்பு(?:ப்பா|ம்மா|ங்கப்பா)?|அனுப்பி(?:டுங்க|டு|டுப்பா|ருங்க)|அனுப்பி விடுங்க|வந்து?டுங்க|வாப்பா|வந்துருங்க|vaanga|vanga|anuppunga|anupunga|anupidunga|varalam|varattum|வரலாம்|வரட்டும்|வாங்க|வாருங்கள்|அனுப்புங்க|அனுப்புங்கள்|கொண்டு வாங்க|i'll be waiting(?: for you)?|waiting for you
|{_WHO} (?:will|shall) be (?:at )?(?:home|there|available)(?: only)?|(?:i'll|we'll) be (?:at )?(?:home|there|available)(?: only)?
|(?:main |mai |hum |mummy |papa )?ghar (?:pe|par|pr) (?:hi )?(?:rahunga|rahungi|rahenge|rahengi|milunga|milungi|hoon|hu)|(?:main |mai |hum )?(?:rahunga|rahungi|rahenge) ghar (?:pe|par|pr)|mil jaunga|mil jaungi
|(?:मैं |हम )?घर पर (?:ही )?(?:रहूंगा|रहूंगी|रहेंगे|मिलूंगा)|(?:naan )?veetla iru\w*pen|(?:நான் )?வீட்டில் (?:தான் )?இருப்பேன்
|(?:the |my )?(?:time|timing|slot|day) (?:is|are) (?:correct|right|fine|ok|okay|perfect)|(?:yahi |wahi )?(?:time|slot|din) (?:bilkul )?(?:sahi|theek|thik|ok) (?:hai|h|rahega)|(?:समय|टाइम) (?:बिल्कुल )?(?:सही|ठीक) है"""
# Their half of a cash delivery. It limits nothing.
_READY = r"""(?:and |main |mai |i )?(?:(?:will |shall )?(?:keep|have) (?:the |my |exact )?(?:cash|money|amount|change|rs ?\d{2,5}|\d{2,5})(?: cash| rupees)? ready|(?:i'll|we'll) (?:keep|have) (?:the |my |exact )?(?:cash|money|amount|change|rs ?\d{2,5}|\d{2,5})(?: cash| rupees)? ready|(?:the )?(?:cash|money|amount|change) (?:will be|is) ready|(?:cash|paise|paisa|amount|change|rupaye) (?:bhi )?(?:ready|taiyaa?r|tayyar|tayar) (?:rakhunga|rakhungi|rakhenge|rahega|rahenge|hai|hain|h))|(?:मैं )?(?:कैश|पैसे|पैसा|रुपये) (?:भी )?(?:तैयार|रेडी) (?:रखूंगा|रखूंगी|रखेंगे|रहेगा|रहेंगे|है|हैं)|(?:காசு|பணம்|கேஷ்) (?:ரெடியா |ரெடி )(?:வெச்சிருக்கேன்|வெச்சிருப்பேன்|வைக்கிறேன்|வச்சிருக்கேன்|வச்சிருப்பேன்|இருக்கும்|இருக்கு)|kaasu ready(?:a|aa)? (?:irukku|irukkum|vachiruppen|vechiruppen|vachirukken)"""
_DATA = r"""(?:address|pata|time|slot|date|din) (?:(?:bhi|bilkul|ekdum|ab|ab to|hi|to|bhi ekdum) )*(?:sahi|theek|thik|ok|correct) (?:hai|h|he)|(?:पता|एड्रेस|टाइम|समय|दिन) (?:(?:भी|बिल्कुल|एकदम|अब|ही|तो) )*(?:सही|ठीक) है|(?:the )?(?:address|time|date|day|slot) (?:is|looks) (?:also |all |now )?(?:correct|right|fine|ok|okay|good)(?: too| also| now)?|(?:அட்ரஸ்|முகவரி|டைம்|நேரம்)(?:உம்|மும்)? (?:சரி|கரெக்ட்)(?:தான்| தான்)?|(?:அதான்|அதுதான்|இதுதான்|இதான்|அதேதான்|அதே|இதே) (?:அட்ரஸ்|முகவரி)|(?:adhaan|adhan|idhaan|adhe|idhe) (?:address|addresu)|(?:yes )?(?:it's |its |it is )?this address|(?:இந்த) (?:அட்ரஸ்|முகவரி)(?: தான்)?|(?:isi|इसी) (?:address|pate|पते|एड्रेस) (?:pe|par|पर|पे)|(?:dukan|dukaan|ghar|office|shop) (?:pe|par|pr) (?:hi)|(?:दुकान|घर|ऑफिस) (?:पर|पे) ही|(?:கடைக்கு|வீட்டுக்கு|ஆபீஸுக்கு) (?:தான்|தாங்க)|(?:the |my |all )?(?:address|details) (?:is|are) (?:correct|right|fine|ok|okay|perfect)|(?:address|pata) (?:bilkul )?(?:sahi|theek|thik|ok) (?:hai|h)|पता (?:बिल्कुल )?(?:सही|ठीक) है|முகவரி சரி
|(?:that|this|it) is my address|(?:sahi|सही) (?:address|पता) (?:hai|है)"""
_PAY = r"""(?:online|upi|digital|ऑनलाइन|यूपीआई)(?: (?:hi|ही))?(?: (?:payment|pay|पेमेंट))?(?: (?:kar ?na|karna|karni|karunga|karungi|kar dunga|kar dungi|करना|करनी|करूंगा|करूंगी|कर दूंगा|कर दूंगी))?(?: (?:hai|h|he|है))?|(?:cod|cash) hata (?:do|dijiye|dena)|(?:kar ?do|krdo|karo|kar dijiye|कर दो|कर दीजिए) (?:online|prepaid|upi|ऑनलाइन|प्रीपेड)(?: payment)?|(?:மாத்துங்க|மாத்திடுங்க|மாத்திருங்க|மாற்றுங்கள்|மாற்றவும்|maathunga|maathidunga|maathirunga|mathidunga)|(?:badal|change|switch) (?:do|dijiye|kar ?do|kar dijiye)|बदल (?:दो|दीजिए|दीजिये)|i will pay (?:now|online)|(?:please )?(?:send|share) (?:me )?(?:the )?(?:payment )?link|(?:payment )?link (?:bhejo|bhej do|bhej dijiye|bhejiye)|लिंक (?:भेजो|भेज दो|भेज दीजिए)|லிங்க் அனுப்புங்க(?:ள்)?|(?:please )?(?:switch|change)(?: it| this| that| me)?(?: to (?:online|prepaid|upi)(?: payment)?)?|(?:online|prepaid|upi|ऑनलाइन|प्रीपेड) (?:payment )?(?:pe |par |mein |में |पर )?(?:switch |change |बदल |स्विच )?(?:kar ?do|kar dijiye|karo|कर (?:दो|दीजिए|दीजिये|दें)|दीजिए|दो)|ஆன்லைனு?(?:க்கு)? ?(?:மாத்துங்க|மாற்றுங்கள்|மாத்திடுங்க|பண்ணுங்க)|ஆன்லைனுக்கு (?:மாத்துங்க|மாற்றுங்கள்|மாத்திடுங்க)"""
# "Papa has said yes": the family member who types passes on the answer. It needs a yes of their own before it.
_RELAY = r"""(?:papa|mummy|mumma|bhai|bhaiya|didi|पापा|मम्मी|माँ|मां|भाई|भैया|पिताजी|दीदी) (?:keh|bol|कह|बोल) (?:rahe|rahi|raha|रहे|रही|रहा) (?:hai|hain|h|है|हैं)|(?:papa|mummy|mumma|mom|dad|bhai|bhaiya|wife|husband|didi|appa|amma|anna|akka|he|she|they|my (?:father|mother|wife|husband|son|daughter|brother|sister))(?: ne)?(?: bhi)? (?:(?:has |have |also )*(?:said|says|say) (?:yes|ok|okay)|(?:haan|ha|ok|yes) (?:bola|boli|bole|bol diya|kaha|keh diya|kar diya)(?: (?:hai|h))?|(?:ok|okay|seri|sari|yes) (?:sollitaru|sollitanga|solliyachu|sonnaru|sonnanga|solraru|solranga))
|(?:पापा|मम्मी|माँ|मां|भाई|भैया|पिताजी|उन्होंने|दीदी|पति|पत्नी)(?: ने)?(?: भी)? (?:हां|ओके|ठीक है) (?:बोला|बोली|बोल दिया|कहा|कह दिया|कर दिया)(?: है)?|(?:அப்பா|அம்மா|அண்ணா|அக்கா)(?:வும்)? (?:ஓகே|சரி|சரின்னு) (?:சொல்லிட்டார்|சொல்லிட்டாரு|சொல்லிட்டாங்க|சொன்னார்|சொன்னாங்க)"""
_WHEN = (
    r"ki|की|का|on|at|by|in the|only|ko|ke time|hi|me|mein|को|में|ही|is (?:fine|ok|okay|good|perfect|correct)"
)
_IT = r"it|this one|that one|mine|my one|the item|this|this order|the order|my order|order|this parcel|the parcel|parcel|the product"
_NOT_NEXT = r"(?! (?:the |my |this |that )?(?:return|rto|cancel|refus|reject|nahi|nahin|nhi|mat|mt|na|not|vendam|venam)\w*)"
_SEND_BACK = rf"""(?:kar ?do|krdo|karo|kar dijiye|कर दो|कर दीजिए|करो) (?:return|cancel|wapas|wapis|vapas|रिटर्न|कैंसल|वापस)|(?:return|wapas|wapis|vapas|वापस|रिटर्न) (?:hi|ही)(?: (?:kar ?na|kar ?do|karo|bhejna|bhej ?do|करना|कर दो|भेजना|भेज दो|करो)(?: (?:hai|h|है))?)?|(?:return|ரிட்டர்ன்|ரிட்டன்) (?:thaan|than|dhan|dhaan|தான்)
|(?:haan|haa|ha|yes|हां|जी हां) (?:wapas|wapis|vapas|वापस)|cancel (?:{_IT}|the delivery|delivery){_NOT_NEXT}|return (?:{_IT})(?: back)?(?: to (?:the )?seller)?{_NOT_NEXT}|(?:send|take) (?:it|this|the parcel|the order|my order|this order) back(?: to (?:the )?seller)?|take back|(?:send|take|give) (?:it|this|the parcel) back(?: to (?:them|him|the (?:seller|shop|company|store)))?
|(?:le lo|le jao|le lijiye|bhej do) (?:wapas|wapis|vapas)|(?:ले लो|ले जाओ|ले लीजिए|भेज दो) वापस|laut[ae] hi (?:do|dijiye)|(?:pakka )?lauta(?: hi)? (?:do|dijiye|dena)|लौटा ही (?:दो|दीजिए)|(?:लौटा|वापस भेज|वापस कर) (?:ही )?(?:दो|दीजिए|देना)
|जहां से (?:आया|आई) (?:है|था)? ?(?:वहीं|वही|उधर ही) (?:वापस|वापिस) (?:भेज|कर|लौटा) (?:दो|दीजिए|देना)|jahan se (?:aaya|aya) (?:hai |tha )?(?:wahin|wahi|vahi) (?:wapas|wapis|vapas) (?:bhej|kar) ?(?:do|dijiye|dena)
|(?:வந்த இடத்துக்கே|கடைக்கே|கடைக்காரருக்கே|கடைக்காரருக்கு|அவங்களுக்கே|kadaikke|kadaikaararukke|vandha idathukke) (?:(?:ரிட்டர்ன்|ரிட்டன்|return) (?:பண்ணிடுங்க|பண்ணுங்க|பண்ணிருங்க|pannunga|pannidunga)|(?:திருப்பி|thiruppi) (?:அனுப்பிடுங்க|அனுப்புங்க|அனுப்பிருங்க|anuppidunga|anuppunga))
|(?:proceed|go ahead) with (?:the )?(?:return|cancellation)|(?:order )?(?:cancel|cancle|return) (?:hi )?(?:kar ?do|kr ?do|karo|kardo|kar dijiye|kar dena|kijiye|pannunga|pannidunga|hi karna hai|karna hai)
|(?:wapas|wapis|waapas|vapas|vapis) (?:le jao|le jaiye|le jana|bhejo|bhej ?do|bhej dijiye|bhej dena|kar ?do|kar dijiye|karo)|lauta (?:do|dijiye|dena)
|(?:order |ऑर्डर )?(?:कैंसल|कैंसिल|रद्द|रिटर्न) (?:कर (?:दो|दीजिए|दीजिये|देना|दें)|करो|करें|कीजिए)|(?:वापस|वापिस) (?:भेजो|भेज (?:दो|दीजिए|दीजिये|देना|दें)|ले (?:जाओ|जाइए|जाना)|कर (?:दो|दीजिए))|(?:le jao|le jaiye|bhej do|kar do) (?:wapas|wapis|vapas|vapis)|लौटा (?:दो|दीजिए|दीजिये)
|(?:thiruppi|thirupi) (?:anuppunga|anupunga|anuppidunga)|திருப்பி (?:அனுப்புங்கள்|அனுப்புங்க|அனுப்பவும்|அனுப்பிடுங்க|அனுப்பி ?விடுங்கள்|அனுப்பி ?விடுங்க)
|(?:ஆர்டர் |ஆர்டரை )?(?:ரத்து|கேன்சல்|ரிட்டர்ன்) (?:செய்யுங்கள்|செய்யவும்|பண்ணுங்க|பண்ணுங்கள்|பண்ணிடுங்க|செய்து விடுங்கள்)|(?:aama|ama|ஆமா|ஆமாம்) (?:anuppidunga|அனுப்பிடுங்க|அனுப்புங்க)"""
_REFUSE = r"""(?:हमें |मुझे |हमको )?नहीं रखना(?: है)?|(?:mujhe |hame |humko )?(?:nahi|nahin|nhi) rakhna(?: hai)?|(?:i |we )?(?:do not|don't|dont) want to keep (?:it|this)|(?:i )?(?:really )?(?:do not|don't|dont) (?:want|need) (?:it|this|this order|the order|this parcel|the parcel)(?: any ?more)?|i no longer (?:want|need) (?:it|this)
|(?:mujhe )?(?:ye |yeh |ab )?(?:pakka )?(?:hi )?(?:nahi|nahin|nhi) (?:chahiye|chaiye|chahie|lena|lena hai)|(?:मुझे )?(?:यह |ये |अब )?(?:नहीं) (?:चाहिए|चाहिये|लेना|लेना है)
|(?:i )?(?:did not|didn't|didnt|never) order(?:ed)?(?: it| this)?|(?:maine )?(?:ye |yeh )?order (?:hi )?(?:nahi|nahin|nhi) (?:kiya|kia)(?: tha| hai)?|(?:मैंने )?(?:ऑर्डर) नहीं किया(?: था| है)?"""


def _one(*parts: str) -> str:
    return "|".join(nlu.fold(p.replace("\n", "")) for p in parts)


def _whole(*parts: str) -> re.Pattern:
    return re.compile(rf"(?:(?:{_one(*parts)})(?: |$))+")


_HOURS = r"\d{1,2}(?:st|nd|rd|th)|\d{1,2}(?: \d{2})? ?(?:am|pm|baje|bje|बजे|மணி\w*)"
_AGREES = re.compile(rf"(?:^| )(?:{_one(_YES, _FITS, _DO, _GOOD, 'book it')})(?= |$)")
# What each question may be answered with. "OK, bring it" books a slot; it does not approve a new address or payment.
_TO_CHANGE = {
    "slot": _whole(_YES, _FITS, _POLITE, _DO, _GOOD, _COME, _DATA, _READY, _RELAY, _WHEN),
    "address": _whole(_YES, _FITS, _POLITE, _DO, _GOOD, _DATA, _RELAY, _WHEN),
    "prepaid": _whole(_YES, _FITS, _POLITE, _DO, _GOOD, _PAY, _RELAY, _WHEN, _YES_SEND),
}
# A return: yes and politeness, with the refusal or the request to send it back said once.
_NO_NEED = "vendam|venam|வேண்டாம்"
_SURE = _one(
    _YES.replace("|noted", ""),
    _POLITE,
    _DO,
    _NO_NEED,
    "(?:it|that) is (?:correct|right)|(?:sahi|theek|thik|pakka|confirm) hai|(?:सही|ठीक|पक्का) है",
)
# "I know it can't be undone" repeats our own warning back. It makes a yes firmer, not weaker.
_KNOWS = _one(
    r"""(?:samajh|samaj) (?:gaya|gayi|gya|liya|chuka)(?: (?:hu|hun|hoon|hai))?|(?:समझ) (?:गया|गई|लिया)(?: (?:हूं|है))?|(?:i )?(?:understood|got it)|purinjidhu|purinjadhu|புரிஞ்சுது|புரிஞ்சது|(?:(?:मुझे )?(?:पता|मालूम) है(?: कि)? )?(?:दोबारा|दुबारा|फिर) नहीं (?:आएगा|आयेगा|मिलेगा)|(?:dobara|dubara|phir) (?:nahi|nhi|nahin) (?:aayega|ayega|milega)|no need to (?:ask|check|confirm)(?: (?:me|it|this))?(?: again| once more)?|(?:it )?(?:will not|won't|wont) come (?:back|again)|(?:and )?(?:(?:i|we) (?:know|understand|am aware|agree)(?: that)? )?(?:it|this|its|it's|that) ?(?:can ?not|can't|cant|cannot|won't|wont) be (?:undone|reversed|changed|taken back)(?: later)?
|(?:(?:i|we) (?:know|understand)(?: that)? )(?:it is|it's|its|this is) (?:final|permanent)|(?:it is|it's|its|this is) (?:final|ok|okay|fine)|final (?:hai|h|he)
|(?:mujhe |humko |hame )?(?:pata|malum|maloom) (?:hai|h)(?: ki)?(?: (?:baad (?:me|mein) )?(?:ye |yeh )?(?:badla|badlega|badal|change|wapas) ?(?:nahi|nhi|nahin)(?: (?:ja sakta|hoga|sakta|jayega))?)?|(?:mujhe )?(?:pata|malum|maloom) (?:hai|h)(?: ki)? (?:ye |yeh )?(?:cancel|change|undo|wapas|badal|badla) (?:nahi|nhi|nahin) (?:hoga|milega|aayega|hota|ho sakta|ho payega|kar sakte|ja sakta)(?: baad (?:me|mein))?|(?:baad (?:me|mein) )(?:badla|badlega|change) (?:nahi|nhi|nahin)(?: (?:ja sakta|hoga))?
|(?:मुझे )?(?:पता|मालूम) है(?: कि)?(?: (?:बाद में )?(?:यह |ये )?(?:बदला|बदलेगा) नहीं(?: (?:जा सकता|जाएगा))?)?|फाइनल है
|(?:எனக்கு )?தெரியும்|(?:பரவாயில்ல|பரவாயில்லை)"""
)
# "Yes, return. No more changes." closes the matter; it asks for nothing.
_CLOSED = _one("(?:and )?no (?:more |further )?changes?|paravala|paravaillai|parva ?illa|பரவாயில்ல|பரவால்ல")
_ONE_BACK = _one(
    _SEND_BACK,
    _REFUSE,
    "cancel(?: (?:the )?(?:order|delivery))? and return(?: it)?|go ahead and (?:cancel|return)(?: it)?|cancel|return|return back|return to (?:the )?seller",
)
_TO_RETURN = re.compile(
    rf"(?:(?:{_SURE}|{_KNOWS}|{_CLOSED})(?: |$))*(?:(?:(?:mera|meri|mere|apna|ye|yeh|is|hamara|मेरा|मेरी|यह|ये|अपना|हमारा)(?: (?:wala|wali|parcel|order|वाला|वाली|पार्सल|ऑर्डर))? (?:ko |को )?)?(?:(?:{_one(_REFUSE)}) (?:(?:{_one(_POLITE, 'so|and|aur|और')}) )?(?:{_one(_SEND_BACK)})|{_ONE_BACK})(?: |$))?(?:(?:{_SURE}|{_KNOWS}|{_CLOSED})(?: |$))*"
)
_DECIDES = re.compile(rf"(?:^| )(?:{_one(_YES, _DO)}|{_ONE_BACK})(?= |$)")
# "Vendam" to "shall we send it back?" may be a no to either. With a clear "aama" before it, it is not.
_BARE_NO = re.compile(nlu.fold(rf"^(?:(?:seri|sari|சரி|ok) )?(?:{_NO_NEED})(?: |$)"))
_KNOWN = re.compile(
    "[👍✅👌💯🙏😊🙂😀😃😄😁😇🤗🥰😍🙌👏🤝💐🌹🌸🌺❤♥💚💙💛🧡☺😌\U0001f3fb-\U0001f3ff\ufe0f\u200d]"
)
_PICTURE = re.compile("[\U0001f000-\U0001faff\u2600-\u27bf]")

# Agreeing phrases put together to mean something else: sarcasm, laughter, "please correct it".
_NOT = re.compile(
    r"\?|？|^\W*(?:ha\W*){3,}$|(?<![a-z])(?:yeah,?\s+right|(?:pls|please|plz)\s+correct|come\s+on|confirm\s+me)(?![a-z])"
    r"|(?:(?<![a-z])(?:sahi|theek|thik|tik|correct|right)|सही|ठीक)\s+(?:kar|kr|kij|pann?[ui]|ho\s|कर|कीज|हो\s|பண்ண)|சரி[^\s,.!]*\s+பண்ண"
)


# "Hello sir, yes", "arre haan": hello comes before the answer, it is not part of it.
_HELLO = re.compile(
    r"^\W*(?:(?:hi|hii|hello|helo|hey|hlo|namaste|namaskar(?:am)?|namasthe|vanakkam|vanakam|salaam|good (?:morning|afternoon|evening)|arre+|arey|are(?= (?:haa?n|ha|ji|bhai))|नमस्ते|नमस्कार|प्रणाम|हेलो|हैलो|अरे|வணக்கம்|ஹலோ)(?: (?:ji|sir|madam|bhai|bhaiya|जी|சார்|sar))?(?![a-z\u0900-\u0963\u0b80-\u0be5])\W*)+(?=\S)"
)


def _unclear(folded: str) -> bool:
    return bool(len(folded) > 160 or _NOT.search(folded) or _PICTURE.search(_KNOWN.sub("", folded)))


_RIGHT = re.compile(r"(?<![a-z'])(?:rite|rght|rigth|ryt|corect|currect|corrct|crct|correctt)(?![a-z'])")


def _plain(folded: str) -> str:
    text = re.sub(r"[👍✅👌💯]", " yes ", _HELLO.sub("", folded))
    text = _RIGHT.sub(lambda m: "right" if m[0][0] == "r" else "correct", text)
    text = re.sub(r"(?<![a-z])(?:tats|thats|dats|thts)(?![a-z])", "that's", text)
    return " ".join(re.sub(r"[^\w'\u0900-\u0963\u0b80-\u0bff]+", " ", text).split())


_NUMBER_IS_RIGHT = re.compile(
    r"(?<![\w/-])((?:[a-z]-?)?\d{1,4}(?:[/-]\d{1,4})?[a-z]?)\s+(?:is\s+|hai\s+|h\s+|है\s+)?(?:right|correct|sahi|theek|thik|fine|ok|सही|ठीक|சரி|கரெக்ட்)(?:\s+(?:hai|h|है))?(?![a-z\u0900-\u0963])"
)


_YES_NUMBER = re.compile(
    r"^\W*(?:yes|yeah|yep|ok|haa?n?\s+ji|haa?n?|ji|aama?|seri|हां\s+जी|हां|जी|ஆமா|ஆமாம்|ஆம்|சரி)\W+((?:[a-z]-?)?\d{1,4}(?:[/-]\d{1,4})?[a-z]?)(?:\s+(?:only|hi|ही|தான்|dhan|dhaan|than|thaan))?(?:\s+(?:sahi|theek|thik|correct|right|sari|seri|सही|ठीक|சரி)(?:\s+(?:hai|h|है))?)?\W*$"
)


def number_confirmed(folded: str) -> tuple[str, str | None]:
    """ "Yes, 41 is right" -> ("yes, yes", "41"). The caller checks that 41 is what we asked about."""
    if m := _YES_NUMBER.match(folded):  # "yes 54", "haan 98"
        return "yes", m.group(1)
    m = _NUMBER_IS_RIGHT.search(folded)
    if not m or re.search(r"\d", folded[: m.start()] + folded[m.end() :]):
        return folded, None
    return f"{folded[: m.start()]} yes {folded[m.end() :]}", m.group(1)


# "Yes and call me before coming" is a yes with a wish for the courier. "Yes but call me first" may be a condition.
_AND_CALL = re.compile(
    r"(?:\s(?:and|aur|bas|और|बस|but|par|lekin|पर|लेकिन|ஆனா)(?=\s+<come>))?\s+<come>|(?:\s(?:and|aur|और|bas|बस))?\s+<call>"
)
_COMING = re.compile(r"com(?:e|ing)|deliver|a+ne|a+o|आने|आओ|vara|varu|வர")


def _call(m: re.Match) -> str:
    return " <come> " if _COMING.search(m[0]) else " <call> "


def _without_time(folded: str) -> str:
    """The reply without the day and time it repeats. Whether they are the ones we asked about is checked elsewhere."""
    text = nlu.NO_PROBLEM.sub(" yes ", nlu.respell(folded))
    text = re.sub(  # "ஆமா பதினேழு தான்". The date itself is read by `extract_when`
        r"(\S+)\s+(?:தான்|ही|hi|tarikh|तारीख|தேதி)(?![a-z\u0900-\u0963])",
        lambda m: " " if m[1] in nlu._DAY_NAMES else m[0],
        text,
    )
    text = _AND_CALL.sub(" ", nlu.CALL_FIRST.sub(_call, nlu.ON_TIME.sub(" ", text)))
    for month in nlu.MONTHS:
        text = re.sub(
            rf"(?:\d{{1,2}}(?:st|nd|rd|th)?\s*)?(?:{month.pattern})(?:\s*\d{{1,2}}(?!\d))?", " ", text
        )
    text = re.sub(_HOURS, " ", _plain(text))
    for pattern in (*(p for _, p in nlu.DAY_WORDS), *nlu.WEEKDAYS, *nlu.SLOT_WORDS.values()):
        text = re.sub(rf"(?:{pattern.pattern})[{nlu.TAM}]*", " ", text)  # with its Tamil case ending
    return " ".join(text.split())


def to_change(folded: str) -> frozenset[str]:
    """Which of the questions this is a plain yes to."""
    if _unclear(folded):
        return frozenset()
    if sum(bool(p.search(folded)) for p in nlu.SLOT_WORDS.values()) > 1:
        return frozenset()  # "ok, evening and morning"
    text = _without_time(folded)
    if not text or not _AGREES.search(text):
        return frozenset()
    kinds = {kind for kind, grammar in _TO_CHANGE.items() if grammar.fullmatch(text)}
    if "prepaid" in kinds and "slot" not in kinds and _OPENS_WITH_YES.match(text):
        kinds.add("slot+prepaid")  # "haan, online kar do" to a time and the online payment read back together
    return frozenset(kinds)


# A yes in words the grammar does not know: "yes go", "haan beta khush raho", "ஆமா ராசா". Rules alone ask again.
# If the reply opens or closes with a clear yes and nothing in it objects, limits, asks or names something new, then a
# model that also reads a plain yes settles it. Neither can do it alone, and never for a return.
_CLEAR_YES = _one(
    r"""yes+|yeah|yep|yup|ok+|okay|sure|correct|right|confirm(?:ed)?|absolutely|definitely|of course|perfect|go ahead|haa+n?|hanji|haanji|ji haan|bilkul|zaroor|sahi hai|theek hai|thik hai
|aama+|aamaam|aamam|seri|sari|seringa|हां|जी|जी हां|बिल्कुल|जरूर|ठीक है|सही है|ஆம்|ஆமா|ஆமாம்|ஆமாங்க|சரி|சரிங்க|கரெக்ட்|கண்டிப்பா"""
)
_OPENS_WITH_YES = re.compile(rf"(?:(?:{_one(_POLITE)}) )*(?:{_CLEAR_YES})(?= |$)")
_ENDS_WITH_YES = re.compile(rf"(?:^| )(?:{_CLEAR_YES})(?: (?:{_one(_POLITE)}))*$")
_OBJECTS = re.compile(
    nlu.fold(
        r"""(?<![a-z'])(?:no|not|non|none|never|nope|nah|neither|nor|without|cannot|\w+n't|dont|cant|wont|isnt|doesnt|didnt|if|unless|but|only|except|though|although|however|until|till|provided
|when|whenever|while|once|after|before|first|then|later|instead|rather|or|maybe|perhaps|may|might|probably|possibly|guess|think|suppose|hope|wish|wait|hold|stop|leave|forget|cancel\w*|return\w*|refund\w*|refus\w*|reject\w*
|what|which|who|whom|whose|why|how|where|wrong|incorrect|mistake|change\w*|different|another|other|else|new|old|check\w*|ask\w*|confirm with|tell|told|talk|call\w*|phone|decid\w*|busy|out of|travel\w*|also|plus|early|earlier|late|free|discount|offer|less|last time|previous\w*|like you|money|pay|paid|cash|amount|price|open|see|already
|nahi+|nahin|nhi|nai|nay|na|mat|mt|bina|agar|par|pr|lekin|magar|toh?|tabhi|jab|jabtak|tab|warna|varna|ya|shayad|sayad|pehle|pahle|phir|fir|baad|ruko|ruk|rukiye|kya|kyu|kyun|kyon|kaun|kon|kaunsa|konsa|kaise|kese|kab|kaha|kahan|kitna|kitne|galat|galt|badal\w*|badl\w*|dusra|dusri|dusre|doosra|doosri|alag|naya|nayi|purana|purani|puch\w*|pooch\w*|bata\w*|wapas|wapis|vapas|sirf|bas|bus|paisa|paise|abhi|aur|bhi|dekh\w*|soch\w*|bol\w*|pi[ck]h?hl\w*|jaise|laut\w*|gaadi
|illa+|illai|illainga|illana|vendam|venam|venda|vena|aana+|aanal|aanaa|mattum|appuram|apuram|apram|piragu|munnadi|enna|yenna|yaru|yaar|eppo|epo|enga|evlo|evalo|yean|yen|thappu|maathu\w*|maatha\w*|maathi|kettu|kekkanum|paathu|irunga|iru|kooda|vera|vere|\w+aath(?:ee|i)ng\w*|\w+aadh(?:ee|i)ng\w*|\w+(?:iyathu|iyadhu|iyala|maaten|maatten)|pudhu|pazhaya|kaasu|sol\w*|pona|maari|maathiri|pes\w*|paar\w*|paath\w*|paak\w*)(?![a-z])
|नहीं|नही|मत|(?<!\S)ना(?= |$)|(?<!\S)न(?= |$)|बिना|अगर|यदि|(?<!\S)पर(?= |$)|लेकिन|मगर|किंतु|परंतु|(?<!\S)तो(?= |$)|तभी|जब|तब|वरना|(?<!\S)या(?= |$)|शायद|पहले|फिर|बाद|रुक|क्या|क्यों|कौन|कैसे|कब|कहां|कितन|गलत|बदल|दूसर|अलग|नया|नई|पुरान|पूछ|बता|वापस|सिर्फ|केवल|(?<!\S)बस(?= |$)|पैस|अभी|(?<!\S)और(?= |$)|(?<!\S)भी(?= |$)|देख|सोच|बोल|पिछल|जैसे|लौट
|இல்ல|இல்லை|வேண்டா|வேணா|ஆனா|ஆனால்|மட்டும்|அப்புறம்|அப்பறம்|பிறகு|முன்னாடி|முன்பு|முதல்ல|என்ன|யார்|யாரு|எப்போ|எப்ப|எங்க|எவ்வள|எவ்ளோ|ஏன்|தப்பு|தவறு|மாத்த|மாத்து|மாற்ற|மாற்று|கேட்|பாத்து|பார்த்து|இருங்க(?= |$)|கூட(?= |$)|வேற|புது|பழைய|காசு|பணம்|(?<!வர )சொல்(?!லிடுங்க)|பேசு|பேசி|பாரு|பாக்க|போன |மாதிரி|மாரி|ரிட்டர்|திருப்பி|கேன்ச|னா(?= |$)|\S+(?:னா|ன்னா|லன்னா|ால்)(?= |$)|\S+ணுமா|\S*ாதீ\S*|\S*ாதே(?= |$)|\S*(?:யாது|டாது|காது|ராது)(?= |$)|\S+வில்லை|\S+மாட்ட\S*|\S+(?:க்க|ண்ண|ய்ய|ட்ட|டிய|ரிய)ல(?= |$)""".replace(
            "\n", ""
        )
    )
)


# "Yes, the seventeenth" to a question about the fourteenth. "Ek" and "do" also mean "a" and "do it".
_NUMBERS = re.compile(
    r"\d|(?<![\w\u0900-\u0bff])(?!(?:ek|do|एक|दो|ஒரு)(?![\w\u0900-\u0bff]))(?:"
    + "|".join(
        sorted(map(re.escape, {*nlu.SPOKEN_HOUR, *nlu._DAY_NAMES, *nlu._ORDINALS}), key=len, reverse=True)
    )
    + r"|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)"
    r"(?![a-z\u0900-\u0963])"
)
_BRINGS = re.compile(rf"(?:^| )(?:{_one(_COME)})(?= |$)")


_SERI_DO = re.compile(r"சரி(?:ங்க)?\s+(?:பண்ணுங்க|பண்ணிடுங்க|பண்ணுங்கள்)")
_NO_WORRY = re.compile(
    r"(?<![a-z])(?:do not|don't|dont) worry(?![a-z])|(?<![a-z])(?:tension|chinta) (?:mat|na) (?:lo|karo)"
)


def near_yes(folded: str) -> frozenset[str]:
    """Which questions a reply may be a yes to, when it has friendly words around the yes that the grammar does not
    know. Not enough on its own: the caller also needs the model to read a plain yes."""
    if _SERI_DO.fullmatch(_plain(folded)):
        return frozenset({"slot"})  # to an address or a payment "seri pannunga" may also mean "put it right"
    if _unclear(folded):
        return frozenset()
    text = _NO_WORRY.sub(" ", _without_time(folded))
    if not text or _NUMBERS.search(text) or len(text.split()) > 14 or _OBJECTS.search(text):
        return frozenset()
    if not (_OPENS_WITH_YES.match(text) or _ENDS_WITH_YES.search(text)):
        return frozenset()
    # "Yes, bring it" says little about a new address or about paying online.
    return frozenset({"slot"} if _BRINGS.search(text) else _TO_CHANGE)


_NAMES_RETURN = re.compile(
    rf"(?:^| )(?:{_one(_SEND_BACK)}|return(?: back)?|send back|wapas|wapis|vapas|cancel|वापस|वापिस|रिटर्न|कैंसल|रद्द|रिटन|ரிட்டர்ன்|ரிட்டன்|ரத்து)(?= |$)"
)
_FIRM = re.compile(
    rf"(?:^| )(?:{_one(_YES)}|i(?:'m| am) sure|sure|pakka|confirm|पक्का|உறுதியா(?:க|த்தான்)?|கண்டிப்பா|theriyum|தெரியும்)(?= |$)"
)
# All that may stand beside the yes and the return: who gets it, and "that is what I am saying".
_BESIDE = re.compile(
    rf"(?:^| )(?:{_one(_POLITE, _KNOWS, _CLOSED)}|to|toh|तो|तो फिर|ko|को|hi|ही|it|this|parcel|the|my|order|back|seller|shop|company|store|dukan|dukaan|sellerku|kadaikku|kadaikke|दुकान|कंपनी|सेलर|विक्रेता|पार्सल|ऑर्डर|பார்சல்|பார்சலை|ஆர்டர்|கடைக்கு|கடைக்கே"
    r"|(?:that is|that's|thats) what i (?:said|want|am saying)|(?:main |mai )?(?:keh|bol) (?:raha|rahi|diya|diye|di)(?: (?:hu|hun|hoon|na|to))?|(?:मैं )?(?:कह|बोल) (?:रहा|रही|दिया|दी)(?: (?:हूं|ना|तो))?|(?:தான் )?(?:சொல்றேன்|சொல்லிட்டேன்|சொன்னேன்)|(?:dhan |than )?(?:solren|sollitten|sonnen)|thaan|than|dhan|தான்"
    r"|kar ?do|karo|kar dijiye|bhej ?do|भेज दो|कर दो|कर दीजिए|pannunga|பண்ணுங்க|பண்ணிடுங்க)(?= |$)"
)
_CANCELS = re.compile(r"cancel|कैंसल|रद्द|கேன்சல்|ரத்து")
_RETURNS = re.compile(r"return|wap[ai]s|vapas|back|वापस|वापिस|रिटर्न|लौटा|ரிட்ட|திருப்பி|thiruppi")


def near_return(folded: str) -> bool:
    """Do they say yes and name the return once more, in an order the grammar does not know? Only words from a short
    list may stand beside it. Still not enough on its own, because a return is final: the model must read the same."""
    text = _plain(folded)
    if _unclear(folded) or _BARE_NO.search(text) or len(text.split()) > 12:
        return False
    if _CANCELS.search(text) and _RETURNS.search(text):
        return False  # "yes, cancel the return"
    if re.search(r"seller|shop|store|company|विक्रेता|सेलर", text) and not _RETURNS.search(text):
        return False  # "cancel the seller"
    if not _NAMES_RETURN.search(text) or not _FIRM.search(text):
        return False
    for pattern in (_NAMES_RETURN, _FIRM, _BESIDE):
        for _ in range(3):
            text = " ".join(pattern.sub(" ", text).split())
    return not text


def to_return(folded: str) -> bool:
    if _unclear(folded):
        return False
    text = _plain(folded)
    if not text or _BARE_NO.search(text):
        return False
    # "Samajh gaya" says they understood the warning, not that they agree.
    decided = re.sub(r"(?:^| )(?:samajh|samaj|समझ) (?:gaya|gayi|gya|liya|गया|गई|लिया)(?= |$)", " ", text)
    return bool(_TO_RETURN.fullmatch(text) and _DECIDES.search(decided))
