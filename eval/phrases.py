"""Test phrases for the speech accuracy eval: what a user says, and what Bol Pay must understand.

expect: a payee id, "many" (two saved payees share the name, so Bol Pay must ask which), or None
(not a saved payee, so Bol Pay must not pick anyone). amount: rupees.
Hindi lines are written in Devanagari so the Hindi voice reads them the way people say them.
"""
EN, HI = "en", "hi"

PHRASES = [
    # English, Indian accent
    ("Pay Gupta Dairy 60 rupees", EN, "p3", 60),
    ("Send 90 rupees to Raju Auto", EN, "p4", 90),
    ("Pay Apollo Pharmacy 450", EN, "p6", 450),
    ("Send 200 to Anil Kumar", EN, "p7", 200),
    ("Pay Fresh Fruits Corner 120 rupees", EN, "p8", 120),
    ("Pay Maa 2000", EN, "p5", 2000),
    ("Pay Sharma General Store in Saket 180", EN, "p2", 180),
    ("Pay Sharma General Store, Lajpat Nagar, 250", EN, "p1", 250),
    ("Send 75 rupees to the milkman", EN, "p3", 75),
    ("Pay the chemist 320", EN, "p6", 320),
    ("Pay auto wala 50", EN, "p4", 50),
    ("Send mom 1500 rupees", EN, "p5", 1500),
    ("Pay Anil bhai 300", EN, "p7", 300),
    ("Pay the fruit wala 80", EN, "p8", 80),
    ("Pay Sharma store 150", EN, "many", 150),
    ("Send one hundred and twenty rupees to Gupta Dairy", EN, "p3", 120),
    ("Pay Raju Auto two hundred and fifty", EN, "p4", 250),
    ("I want to pay Apollo Pharmacy 99 rupees", EN, "p6", 99),
    ("Pay Salim bhai 60", EN, "p8", 60),
    ("Send 500 to Raju bhaiya", EN, "p4", 500),
    # Hindi
    ("गुप्ता डेयरी को साठ रुपये भेजो", HI, "p3", 60),
    ("राजू ऑटो को नब्बे रुपये भेज दो", HI, "p4", 90),
    ("अपोलो फार्मेसी को चार सौ पचास रुपये भेजो", HI, "p6", 450),
    ("अनिल कुमार को दो सौ रुपये भेजो", HI, "p7", 200),
    ("फ्रेश फ्रूट्स कॉर्नर को एक सौ बीस रुपये दो", HI, "p8", 120),
    ("माँ को दो हज़ार रुपये भेजो", HI, "p5", 2000),
    ("साकेत वाले शर्मा जनरल स्टोर को एक सौ अस्सी रुपये भेजो", HI, "p2", 180),
    ("लाजपत नगर वाले शर्मा जनरल स्टोर को ढाई सौ रुपये भेजो", HI, "p1", 250),
    ("दूधवाले को पचहत्तर रुपये भेजो", HI, "p3", 75),
    ("दवाई वाले को तीन सौ बीस रुपये दे दो", HI, "p6", 320),
    ("ऑटो वाले भैया को पचास रुपये भेजो", HI, "p4", 50),
    ("मम्मी को पंद्रह सौ रुपये भेजो", HI, "p5", 1500),
    ("अनिल भाई को तीन सौ रुपये भेज दो", HI, "p7", 300),
    ("फल वाले को अस्सी रुपये भेजो", HI, "p8", 80),
    ("शर्मा जी की दुकान पर डेढ़ सौ रुपये भेजो", HI, "many", 150),
    ("सलीम भाई को साठ रुपये भेजो", HI, "p8", 60),
    # Hinglish: English shop names inside Hindi
    ("Gupta Dairy को 60 रुपये भेजो", HI, "p3", 60),
    ("Raju Auto को 500 रुपये भेज दो", HI, "p4", 500),
    ("Apollo Pharmacy को 250 रुपये pay करो", HI, "p6", 250),
    ("Fresh Fruits Corner को 100 रुपये भेजो", HI, "p8", 100),
    # Not saved payees: Bol Pay must not pay anyone without asking
    ("Pay Verma Electricals 300", EN, None, 300),
    ("Send 100 rupees to Suresh", EN, None, 100),
    ("रमेश को दो सौ रुपये भेजो", HI, None, 200),
    ("Pay Kavita Beauty Parlour 400", EN, None, 400),
]

# Two voices per language, so results are not tuned to one speaker.
VOICES = {EN: ["en-IN-NeerjaNeural", "en-IN-PrabhatNeural"], HI: ["hi-IN-SwaraNeural", "hi-IN-MadhurNeural"]}
