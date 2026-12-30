/* The app in Hebrew and English.
   The pages are written in English. In Hebrew, every piece of interface text is looked up in HE as it appears, and the
   layout turns right-to-left. Text without an entry stays in English, so a missing translation never breaks anything.
   Chats, notes, file names and other content are never touched (SKIP).
   To add a translation, copy the English text into HE. {n} stands for a number, {} for anything; symbols and emoji
   around the text can be left out. */
window.UI = (() => {
  const HE = {
    "How I learn":"איך אני לומד", "No preferences yet. Start studying as usual.":"עדיין אין העדפות. אפשר להתחיל ללמוד כרגיל.",
    "After lessons, the tutor remembers what helped. Automatic suggestions fade after 90 days. Your choices stay until you change or remove them.":"אחרי השיעור המורה זוכר מה עזר לך. הצעות אוטומטיות פגות אחרי 90 יום. הבחירות שלך נשמרות עד לשינוי או הסרה.",
    "Could not load preferences":"טעינת ההעדפות נכשלה", "Could not save preference":"שמירת ההעדפה נכשלה",
    "Tentative":"התרשמות ראשונית", "Repeated":"עלה בכמה שיעורים", "Requested":"לפי בקשתך", "Confirmed":"באישורך", "Confirm":"אישור",
    "Start with a concrete example":"להתחיל בדוגמה מוחשית", "Start with the general rule":"להתחיל בכלל",
    "Keep explanations brief":"לקצר בהסברים", "Expand intermediate steps":"לפרט את שלבי הביניים",
    "Pose the full problem first":"להתחיל מהבעיה המלאה", "Work through a guided example first":"להתחיל בדוגמה מודרכת",
    "Show a diagram when useful":"להציג תרשים כשזה עוזר", "Prefer a verbal explanation":"להעדיף הסבר מילולי",
    "Emphasize why it works":"להדגיש למה זה עובד", "Emphasize practical use":"להדגיש שימוש מעשי",
    // sidebar
    "Tokens":"אסימונים", "Show cached and uncached tokens":"פירוט אסימונים לפי שימוש במטמון",
    "Last reply, including tool steps":"התשובה האחרונה, כולל שימוש בכלים", "Uncached input":"קלט חדש",
    "Cached input":"קלט מהמטמון", "Output":"פלט", "Total tokens":"סך האסימונים",
    "About {} tokens were sent with your last message, including instructions, tools and conversation history.":"עם ההודעה האחרונה נשלחו כ־{} אסימונים, כולל הוראות, כלים והיסטוריית השיחה.",
    "New":"חדש", "New session (Ctrl+K)":"שיחה חדשה (Ctrl+K)", "Subject":"נושא", "files":"קבצים", "Connect your Moodle site: files and deadlines sync automatically":"חיבור לאתר Moodle: קבצים ומועדים מסתנכרנים לבד",
    "Add PDFs, notes or photos":"הוספת קובצי PDF, סיכומים או תמונות", "See every file in this subject":"כל הקבצים בנושא הזה", "Hebrew ↔ English terms for this subject":"מונחים בעברית ובאנגלית לנושא הזה", "terms":"מונחים",
    "no subject":"ללא נושא", "New subject…":"נושא חדש…", "1 file":"קובץ אחד", "{n} files":"{} קבצים", "only you switch":"רק אצלך ההחלטה", "tutor may switch":"המורה יכול להחליף",
    "The tutor never changes the subject by itself; it only suggests. Click to let it switch.":"המורה אף פעם לא מחליף נושא בעצמו, רק מציע. לחיצה תאפשר לו להחליף.",
    "The tutor may switch or create subjects when the topic changes. Click to lock.":"המורה יכול להחליף או ליצור נושא כשהשיחה עוברת לעניין אחר. לחיצה תנעל.",
    "Modes":"מצבי לימוד", "normal":"רגיל", "Upcoming":"מה מתקרב", "homework":"שיעורי בית", "Plan homework with the tutor":"תכנון שיעורי הבית עם המורה", "Plan":"תוכנית", "open plan":"פתיחת התוכנית", "Parked for later":"נשמר לאחר כך",
    // a concept in the memory map
    "What you've demonstrated":"מה כבר הראית", "With help":"עם עזרה", "Multiple choice":"בחירה מבין אפשרויות", "Independent recall":"שליפה עצמאית",
    "Explanation in your own words":"הסבר במילים שלך", "New multi-step problem":"בעיה חדשה בכמה שלבים", "Original phrasing":"ניסוח עצמאי", "New application":"יישום במקרה חדש",
    "Correct":"נכון", "Partly correct":"נכון חלקית", "Incorrect":"לא נכון", "Introduced":"הוצג בשיעור", "Answer type unknown":"סוג התשובה לא תועד",
    "Independent application still unconfirmed":"עדיין אין עדות ליישום עצמאי", "Tutor note":"הערת המורה", "View in lesson":"לתשובה בשיעור", "Earlier evidence":"דוגמאות קודמות", "Past misunderstandings":"אי־הבנות שעלו בעבר", "Graded questions":"שאלות שנבדקו",
    "You know this well":"הנושא יושב טוב", "Getting there":"בדרך הנכונה", "Needs work":"צריך חיזוק", "Not checked yet":"עוד לא נבדק אצלך",
    "Last practised":"תרגול אחרון:", "Next review":"החזרה הבאה:", "Time to review it":"הגיע הזמן לחזור על זה", "You met this, but haven't answered a question on it.":"הנושא כבר עלה, אבל עוד לא ענית עליו על שאלה.",
    "You missed a question here. Look at it again first.":"הייתה כאן טעות בשאלה. כדאי להתחיל ממנה.", "This builds on something that still needs work. Start there:":"זה נשען על משהו שעוד צריך חיזוק. כדאי להתחיל שם:",
    "See what you already know with a few questions.":"כמה שאלות יראו מה כבר ידוע לך.", "Check me on this":"בדיקה קצרה בנושא", "It's been a while. A few questions will keep it fresh.":"עבר זמן. כמה שאלות ישמרו את זה טרי.", "Review it now":"חזרה עכשיו",
    "You hold this well. Try something harder.":"זה יושב טוב. אפשר לנסות משהו קשה יותר.", "Practise it a little more to make it stick.":"עוד קצת תרגול וזה יישאר.",
    "Your answers":"התשובות שלך", "{n} of {n} right":"{} מתוך {} נכונות", "Learn these first":"כדאי לדעת קודם", "This opens the way to":"זה פותח את הדרך אל", "More ways to work on it":"עוד דרכים לעבוד על זה", "Lessons and details":"שיעורים ופרטים",
    // the same idea under two names
    "Same idea?":"אותו רעיון?", "Look for the same idea twice":"חיפוש רעיונות כפולים", "Same idea":"אותו רעיון", "Different ideas":"רעיונות שונים", "Joined":"אוחדו", "Joined with":"אוחד עם", "The tutor joined this with":"המורה איחד עם", "Also called":"נקרא גם",
    "Sometimes one idea gets saved under two names, and your answers are split between them. Join the ones that mean the same thing. You can always undo it.":"לפעמים רעיון אחד נשמר בשני שמות, והתשובות שלך מתחלקות ביניהם. כאן מאחדים שמות שמתכוונים לאותו דבר. תמיד אפשר לבטל.",
    "{n} answers":"{} תשובות", "1 answer":"תשובה אחת", "No answers yet":"אין עדיין תשובות", "Reading the list… this takes about half a minute.":"קורא את הרשימה… זה לוקח בערך חצי דקה.", "Nothing new found.":"לא נמצא משהו חדש.", "That didn't work. Try again in a moment.":"זה לא הצליח. כדאי לנסות שוב עוד רגע.", "Undo the newer change to this concept first.":"צריך לבטל קודם את השינוי החדש יותר ברעיון הזה.",
    // Syllabus and study tools
    "Learn by finishing each step yourself":"לומדים דרך השלמת כל שלב בעצמך",
    "Learn one step, defend it, then try a new case":"ללמוד שלב אחד, להסביר אותו ולנסות מקרה חדש",
    "Defend your reasoning one question at a time":"להסביר את דרך החשיבה שלך, שאלה אחת בכל פעם",
    "🧮 Calculator":"🧮 מחשבון", "🔌 Circuit lab":"🔌 מעבדת מעגלים", "📱 Phone buddy":"📱 עוזר בטלפון",
    "🃏 Flashcards":"🃏 כרטיסיות", "🧠 Memory":"🧠 זיכרון",
    "Tools":"כלים", "Syllabus":"סילבוס", "map":"מפה", "Every unit of this subject, and how far you are":"כל היחידות בנושא הזה, וההתקדמות בהן", "learned":"נלמד", "started":"בתהליך", "mastered":"בשליטה מלאה",
    "What proves you've mastered it":"מה מוכיח שליטה מלאה", "Not chosen yet":"עוד לא נבחר", "Language: say it yourself":"שפה: להגיד את זה לבד", "Engineering, science, maths: solve a hard problem":"הנדסה, מדעים, מתמטיקה: לפתור בעיה קשה", "Anything else: use it on a new case":"כל השאר: ליישם על מקרה חדש",
    "Build a syllabus from your goals and course materials.":"אפשר לבנות סילבוס לפי המטרות שלך וחומרי הקורס.",
    "Build syllabus":"בניית סילבוס", "{n} of {n} units learned":"נלמדו {} מתוך {} יחידות", "{n} mastered":"{} בשליטה מלאה", "Start this unit":"להתחיל את היחידה", "Go over it again":"לעבור על זה שוב", "quick pass":"מעבר מהיר", "not started":"עוד לא התחיל",
    "introduced":"הוצג", "recognises it":"מזוהה", "recalls it":"נשלף מהזיכרון", "explains it":"מוסבר במילים שלך",
    "From memory":"מהזיכרון", "In your own words":"במילים שלך", "A hard one":"שאלה קשה", "Say it yourself":"להגיד לבד", "A new case":"מקרה חדש",
    "Answering directly":"תשובה ישירה", "Drawing the course map":"מצייר את מפת הקורס", "Opening a unit":"פותח יחידה", "Recording the unit check":"רושם את בדיקת היחידה",
    // voice
    "Talk":"שיחה", "Talk with the tutor out loud":"שיחה בקול עם המורה", "Say it":"להשמיע", "Download":"הורדה", "Read aloud":"הקראה", "Read":"הקראה", "Stop":"עצירה", "Read to me":"להקריא לי", "Read every reply out loud":"הקראה של כל תשובה בקול", "Listen slowly":"להשמיע לאט", "Listen":"להשמיע", "Speaking. Talk to interrupt":"מדבר. אפשר להתחיל לדבר כדי לעצור", "Got it…":"הבנתי…", "Microphone off":"המיקרופון כבוי", "Listening":"מקשיב", "Mute":"השתקה", "Unmute":"ביטול השתקה", "End":"סיום", "Language you speak":"השפה שלך בשיחה", "The browser blocked the microphone. Allow it next to the address, then try again.":"הדפדפן חסם את המיקרופון. אפשר לאשר אותו ליד הכתובת ולנסות שוב.", "No microphone found":"לא נמצא מיקרופון", "The microphone only works on this computer's own address (localhost).":"המיקרופון עובד רק בכתובת של המחשב הזה (localhost).", "Voice needs one more install. Close UniHarness and run:":"הקול דורש עוד התקנה אחת. צריך לסגור את UniHarness ולהריץ:", "Voice runs on this computer: free, and your voice stays here. It downloads once.":"הקול פועל על המחשב הזה: בחינם, וההקלטות לא יוצאות ממנו. ההורדה חד־פעמית.", "I understood you":"הבנתי אותך", "I heard:":"שמעתי:", "Recording on your computer…":"ההקלטה נוצרת במחשב שלך…", "The recording stopped before it was finished.":"ההקלטה נעצרה לפני הסוף.", "Record it again":"להקליט שוב", "Speed":"מהירות", "Read along":"לקרוא תוך כדי האזנה", "conversation":"שיחה בשפה", "podcast":"פודקאסט", "hands free":"בלי ידיים", "Practise a language out loud: the tutor plays the other person":"תרגול שפה בקול: המורה משחק את הצד השני", "Two hosts talk your material through, to listen to anywhere":"שני מנחים מדברים על החומר, להאזנה בכל מקום", "A short spoken quiz you can do without looking":"חידון קצר בקול, בלי להסתכל על המסך", "Set up 🎧 Talk first: dictation in this browser uses it.":"קודם צריך להפעיל 🎧 שיחה: ההכתבה בדפדפן הזה משתמשת בה.",
    // my mistakes
    "My mistakes":"הטעויות שלי", "Memory map":"מפת הזיכרון", "Search your mistakes…":"חיפוש בטעויות…", "To look at again · {n}":"לחזור עליהן · {}", "Sorted out · {n}":"טופלו · {}",
    "Your answer":"התשובה שלך", "Show the right answer":"הצגת התשובה הנכונה", "What went wrong":"מה השתבש", "What the tutor told you":"מה המורה הסביר",
    "Go to this question":"מעבר לשאלה הזו", "Try a similar question":"שאלה דומה", "I get it now":"הבנתי", "Not a mistake":"זו לא טעות", "Put it back":"החזרה לרשימה",
    "A guess before it was taught":"ניחוש לפני שלמדנו", "You got this topic right later":"בהמשך ענית נכון בנושא הזה", "The questions you missed":"השאלות שבהן טעית",
    "No mistakes to look at. When you miss a question, it shows up here with your answer and a way back to it.":"אין טעויות לחזור עליהן. כשתהיה טעות בשאלה, היא תופיע כאן עם התשובה שלך ודרך חזרה אליה.",
    "The tutor is still answering. Try again in a moment.":"המורה עדיין עונה. כדאי לנסות שוב עוד רגע.",
    "Learned this session":"נלמד בשיחה הזו", "see in brain":"להצגה במוח", "Progress":"התקדמות", "History":"היסטוריה", "See, rename and delete sessions":"הצגה, שינוי שם ומחיקה של שיחות", "Which sessions to show":"אילו שיחות להציג",
    "How I like to learn":"איך נוח לי ללמוד", "Everything":"הכול", "this subject":"הנושא הזה", "This session":"השיחה הזו", "No sessions here yet":"אין כאן שיחות עדיין", "All subjects":"כל הנושאים", "No subject":"ללא נושא",
    "Move, rename or delete":"העברה, שינוי שם או מחיקה", "Move, rename or delete this session":"העברה, שינוי שם או מחיקה של השיחה", "Move to…":"העברה אל…", "Rename":"שינוי שם", "Delete…":"מחיקה…", "Rename session":"שינוי שם השיחה",
    "{}: nothing tracked yet":"{}: אין עדיין מעקב", "{n} due":"{} לחזרה", "{} in {n}d":"{} בעוד {} ימים", "in {n} h":"בעוד {} שעות", "in {n} d":"בעוד {} ימים", "today":"היום", "tomorrow":"מחר",
    "all":"הכול", "New session":"שיחה חדשה", "New session · No subject":"שיחה חדשה · ללא נושא", "(UniHarness tools over MCP/HTTP),":"(כלי UniHarness דרך MCP/HTTP),", "Placeholders:":"מצייני מקום:", "Without":"בלי", "the prompt is sent on stdin. Whatever it prints is the tutor's reply.":"ההנחיה נשלחת דרך stdin. מה שהפקודה מדפיסה הוא תשובת המורה.",
    "plan drawn":"התוכנית שורטטה", "plan redrawn (v{n})":"התוכנית עודכנה (גרסה {})", "Use in other chats":"שימוש גם בצ'אטים אחרים", "Use all {n} in other chats":"שימוש בכל ה-{} גם בצ'אטים אחרים", "✓ in all chats":"✓ בכל הצ'אטים", "Chats without a subject can use this file, and it stays if you delete this chat":"צ'אטים ללא נושא יוכלו להשתמש בקובץ, והוא יישאר גם אם הצ'אט הזה יימחק", "Every chat in this subject can use these.":"כל צ'אט בנושא הזה יכול להשתמש בהם.", "What you learned stays in {}. The conversation goes to the trash, so you can undo it.":"מה שנלמד נשאר ב-{}. השיחה עוברת לאשפה, אז אפשר להתחרט.", "What you learned stays in their subjects. The conversation goes to the trash, so you can undo it.":"מה שנלמד נשאר בנושאים שלהן. השיחות עוברות לאשפה, אז אפשר להתחרט.", "Keep the files in {}":"לשמור את הקבצים ב-{}", "Keep the files in their subjects":"לשמור את הקבצים בנושאים שלהם", "Your other chats there can still use them.":"הצ'אטים האחרים שם עדיין יוכלו להשתמש בהם.", "Delete the files too":"למחוק גם את הקבצים", "They go to the trash with the conversation.":"הם עוברים לאשפה יחד עם השיחה.", "Delete the conversation":"למחוק את השיחה", "And the sessions without a subject?":"ומה עם השיחות ללא נושא?", "deleted session":"שיחה שנמחקה", "nothing tracked yet":"אין עדיין מעקב",
    // modes
    "teach me":"ללמד אותי", "teach and grill":"ללמד ולתחקר", "career path":"מסלול קריירה", "career skills":"הכנה לעבודה", "practice":"תרגול", "mock exam":"מבחן לדוגמה", "presentation":"מצגת", "grill me":"לתחקר אותי", "verify":"בדיקת פתרון", "quick":"חזרה קצרה", "unstuck":"נתקעתי", "research":"מחקר", "explain lecture":"הסבר הרצאה",
    "exam plan":"תוכנית למבחן", "code training":"אימון קוד", "flashcards":"כרטיסיות", "feynman":"שיטת פיינמן", "intuition":"אינטואיציה", "cheatsheet":"דף נוסחאות", "anatomy":"אנטומיה של רעיון",
    "A verified formula sheet in your lecturer's notation":"דף נוסחאות בדוק, בסימונים של המרצה", "Coding drills that level up as you get them right":"תרגילי קוד שנעשים קשים יותר עם כל הצלחה", "A study schedule worked back from your exam date":"לוח לימודים שמחושב לאחור מיום המבחן",
    "Walks through your lecture slides chunk by chunk":"מעבר על שקפי ההרצאה, חלק אחר חלק", "You explain it; it plays a confused student":"ההסבר עליך, וה-AI משחק תלמיד מבולבל", "Turns what you learned into spaced-review cards":"הופך את מה שנלמד לכרטיסיות חזרה",
    "Rapid, harder-and-harder questions to expose gaps":"שאלות מהירות שהולכות ונעשות קשות, כדי לגלות פערים", "Learn it or test it, then get grilled until it holds":"ללמוד או להיבחן, ואז תחקיר עד שזה יושב טוב", "Paste a job posting: learn its skills, then build a project that proves them":"הדביקו מודעת דרושים: לומדים את הכישורים, ואז בונים פרויקט שמוכיח אותם", "CV, project pitch and mock interviews, practised until they're sharp":"קורות חיים, הצגת הפרויקט וראיונות לדוגמה, בתרגול עד שזה חד", "Splits an assignment into a plan to the deadline, then coaches each problem":"מחלק מטלה לתוכנית עד מועד ההגשה ומלווה כל שאלה",
    "Plots and analogies so you feel the math":"גרפים ואנלוגיות כדי להרגיש את המתמטיקה", "Analyses past exams, then runs a timed mock in your lecturer's style":"מנתח מבחנים קודמים ומריץ מבחן בזמן קצוב בסגנון המרצה",
    "Exam-style problems, graded, with hints when you ask":"שאלות בסגנון מבחן, עם בדיקה ורמזים לפי בקשה", "Builds a talk you'll give: outline, slides with notes, then rehearsal":"בונה הרצאה: ראשי פרקים, שקפים עם הערות וחזרה גנרלית",
    "10 easy minutes: due reviews and a few quick wins":"10 דקות קלות: חזרות וכמה הצלחות מהירות", "Searches the web and cross-checks the sources":"מחפש ברשת ומצליב בין המקורות", "Checks your level first, then teaches one step at a time":"בודק קודם את הרמה ואז מלמד צעד אחר צעד",
    "Hints for your homework, never the full answer":"רמזים לשיעורי הבית, אף פעם לא הפתרון המלא", "Finds the first wrong step in your own solution":"מוצא את הצעד השגוי הראשון בפתרון שלך", "Draws ideas as small machines you can play with, while you learn":"מצייר רעיונות כמכונות קטנות שאפשר לשחק איתן, תוך כדי הלימוד",
    // command menu
    "all commands":"כל הפקודות", "file this session under a subject (optional)":"שיוך השיחה לנושא (לא חובה)", "list subjects":"רשימת הנושאים", "list modes":"רשימת מצבי הלימוד", "leave current mode":"יציאה מהמצב הנוכחי", "park a thought for later":"לשמור מחשבה לאחר כך",
    "reset focus timer":"איפוס טיימר הריכוז", "wrap up & save where you stopped":"סיכום ושמירת המקום שבו עצרנו",
    // top bar
    "Focus mode: hide sidebar (Ctrl+.)":"מצב ריכוז: הסתרת סרגל הצד (Ctrl+.)", "measuring what you know":"בודקים מה כבר ידוע", "Click to leave this mode":"לחיצה ליציאה מהמצב", "Engineering calculator (units, ||, complex, conversions)":"מחשבון הנדסי (יחידות, ||, מרוכבים, המרות)",
    "Circuit lab: draw and simulate circuits":"מעבדת מעגלים: שרטוט וסימולציה", "Phone buddy: reviews, deadlines and questions in Telegram":"עוזר בטלפון: חזרות, מועדים ושאלות ב-Telegram", "Flashcards due for review":"כרטיסיות שמחכות לחזרה",
    "Ask a quick side question without derailing the lesson":"שאלה צדדית קצרה בלי להפריע לשיעור", "Aside":"שאלה בצד", "Branch":"הסתעפות", "Branch: dig into a topic in its own conversation; the lesson waits where you left it":"הסתעפות: להעמיק בנושא בשיחה נפרדת. השיעור מחכה באותו מקום",
    "Your lesson plan":"תוכנית השיעור", "Which agent runs your tutor":"איזה סוכן מפעיל את המורה", "agent":"סוכן", "Library":"ספרייה", "Library: your files, sessions, memory and agents":"ספרייה: קבצים, שיחות, זיכרון וסוכנים",
    "Your knowledge brain (Ctrl+B)":"מוח הידע שלך (Ctrl+B)", "Focus time. Click when you take a break":"זמן ריכוז. לחיצה כשיוצאים להפסקה", "{n} min":"{} דק'", "{n} min: break?":"{} דק': הפסקה?", "this chat":"בשיחה הזו",
    "{} (this conversation)":"{} (בשיחה הזו)", "{} (picked for this conversation)":"{} (נבחר לשיחה הזו)", "{} (default). Click to change it for this conversation":"{} (ברירת מחדל). לחיצה לשינוי בשיחה הזו",
    "≈{} sent":"נשלחו ≈{}", "Context: {} tokens used by the last reply.":"הקשר: התשובה האחרונה השתמשה ב-{} אסימונים.", "Context: {} of {} tokens used by the last reply.":"הקשר: התשובה האחרונה השתמשה ב-{} מתוך {} אסימונים.",
    "Context: {} of {} tokens used by the last reply. Claude Code compacts older parts automatically.":"הקשר: התשובה האחרונה השתמשה ב-{} מתוך {} אסימונים. Claude Code מקצר חלקים ישנים לבד.",
    "About {} tokens were sent with your last message: instructions, tools and the recent conversation (only the last ~24k characters of history go to this agent).":"עם ההודעה האחרונה נשלחו כ-{} אסימונים: הוראות, כלים והשיחה האחרונה (לסוכן הזה נשלחים רק כ-24 אלף התווים האחרונים).",
    "Start a new chat; this one is wrapped up into memory first, so the tutor still knows what you covered.":"פתיחת שיחה חדשה. השיחה הזו תסוכם קודם לזיכרון, כך שהמורה יזכור מה עברנו.", "Fresh chat":"שיחה חדשה",
    // chat
    "What are we doing today?":"מה לומדים היום?", "Ask about anything. You don't need to pick a subject.":"אפשר לשאול על כל דבר. לא חייבים לבחור נושא.", "Continue: {} ({n}/{n})":"להמשיך: {} ({}/{})", "10-minute quick review":"חזרה קצרה של 10 דקות", "Teach me something":"ללמוד משהו חדש",
    "Drill me":"ללמוד ולתרגל", "Grill me":"לתחקר אותי", "Check my homework":"לבדוק את שיעורי הבית", "Plan for an exam":"לתכנן לקראת מבחן", "Research a question":"לחקור שאלה", "Study from my own files":"ללמוד מהקבצים שלי",
    "Ask anything, or type / for modes… (drop or paste photos & PDFs)":"אפשר לשאול כל דבר, או להקליד / למצבי לימוד… (אפשר גם לגרור או להדביק תמונות וקובצי PDF)", "Attach photo / PDF":"צירוף תמונה או PDF", "Insert an equation (Ctrl+M or Alt+=)":"הוספת משוואה (Ctrl+M או Alt+=)", "Insert an equation (Ctrl+M)":"הוספת משוואה (Ctrl+M)",
    "Draw a sketch, circuit or diagram":"ציור סקיצה, מעגל או תרשים", "Dictate (click to start/stop)":"הכתבה (לחיצה להתחלה ולעצירה)", "Dictate":"הכתבה", "Dictation language":"שפת ההכתבה", "Enter to send · Shift+Enter new line":"Enter לשליחה · Shift+Enter לשורה חדשה", "Send":"שליחה",
    "Drop files to attach":"אפשר לשחרר כאן קבצים", "{n} attachment":"קובץ מצורף", "{n} attachments":"{} קבצים מצורפים", "Plan updated":"התוכנית עודכנה", "Your plan":"התוכנית שלך", "Open map":"פתיחת המפה", "Thinking…":"חושב…", "Thought":"מחשבה", "Thought for {}s":"חשב {} שניות",
    "click to fold / unfold":"לחיצה לקיפול ולפתיחה", "Could not start":"ההפעלה לא הצליחה", "Upload failed":"ההעלאה נכשלה", "put into your message":"נוסף להודעה", "open full size ↗":"פתיחה בגודל מלא ↗", "Back to lesson":"חזרה לשיעור",
    "Go back to the lesson; the tutor gets a short summary of this branch":"חזרה לשיעור. המורה מקבל סיכום קצר של ההסתעפות", "Branch: {} · the lesson is waiting where you left it":"הסתעפות: {} · השיעור מחכה באותו מקום", "Branch of “{}”: {} · the tutor knows the lesson so far":"הסתעפות מתוך „{}”: {} · המורה מכיר את השיעור עד כה",
    "Open the lesson":"פתיחת השיעור", "Branched into “{}” (open)":"הסתעפות אל „{}” (פתוחה)", "Branched into “{}” and came back":"הסתעפות אל „{}” וחזרה", "Open this branch":"פתיחת ההסתעפות", "Couldn't branch":"ההסתעפות לא הצליחה", "Summarising…":"מסכם…", "Couldn't go back":"החזרה לא הצליחה",
    "Dig into something new":"להעמיק במשהו חדש", "Opens its own conversation that knows the whole lesson. The lesson stays exactly where you left it; come back any time with ↩.":"נפתחת שיחה נפרדת שמכירה את כל השיעור. השיעור נשאר בדיוק באותו מקום, ואפשר לחזור מתי שרוצים עם ↩.", "What do you want to dig into?":"במה להעמיק?",
    "Side questions":"שאלות בצד", "outside the lesson":"מחוץ לשיעור", "Quick question… (doesn't derail the lesson)":"שאלה קצרה… (לא מפריעה לשיעור)", "Ask":"לשאול", "Ask aside":"לשאול בצד", "thinking…":"חושב…",
    "Ask anything here without derailing the lesson: a forgotten definition, a \"wait, what's that symbol?\", a curious tangent.":"אפשר לשאול כאן כל דבר בלי להפריע לשיעור: הגדרה שנשכחה, \"רגע, מה הסימן הזה?\" או משהו שמסקרן.",
    // subject switching
    "New subject":"נושא חדש", "e.g. Guitar, Spanish, Optics":"למשל גיטרה, ספרדית, אופטיקה", "Go to {}?":"לעבור אל {}?", "Move “{}” to {}?":"להעביר את „{}” אל {}?", "This session has been filed under {}.":"השיחה הזו משויכת אל {}.", "Start a new session in {}":"להתחיל שיחה חדשה ב-{}",
    "This one stays in {}. Usually what you want.":"השיחה הזו נשארת ב-{}. בדרך כלל זה מה שרוצים.", "Move this whole session to {}":"להעביר את כל השיחה אל {}", "It was filed in the wrong place: everything learned in it goes to {}.":"היא שויכה למקום הלא נכון: כל מה שנלמד בה עובר אל {}.",
    "Continue here, but in {} from now on":"להמשיך כאן, אבל מעכשיו ב-{}", "What you learned so far stays in {}.":"מה שנלמד עד עכשיו נשאר ב-{}.", "Move it to {}":"להעביר אל {}", "The session, what it taught (memories) and your progress from it.":"השיחה, מה שנלמד בה (זיכרונות) וההתקדמות ממנה.",
    "Could not move it":"ההעברה לא הצליחה", "Moved to {}":"הועבר אל {}", "this session":"השיחה הזו",
    // buttons used everywhere
    "Cancel":"ביטול", "Close":"סגירה", "Save":"שמירה", "Saved ✓":"נשמר ✓", "Open":"פתיחה", "Delete":"מחיקה", "Clear":"ניקוי", "Undo":"ביטול הפעולה", "Undo (Ctrl+Z)":"ביטול הפעולה (Ctrl+Z)", "Continue":"המשך", "Back to chat":"חזרה לצ'אט", "Submit":"הגשה", "Show":"הצגה", "Other…":"אחר…", "Other":"אחר", "Default":"ברירת מחדל",
    "Select":"בחירה", "Select all":"בחירת הכול", "Working…":"עובד…", "Restore":"שחזור", "Name":"שם", "Size":"גודל", "Date":"תאריך", "From":"מקור", "Kind":"סוג", "Sort":"מיון", "Memory":"זיכרון", "search…":"חיפוש…",
    // brain
    "Search your memory… (e.g. stability, enzyme, contract)":"חיפוש בזיכרון… (למשל יציבות, אנזים, חוזה)", "Read files into memory":"קריאת קבצים לזיכרון", "Read this subject's files into the brain":"קריאת קובצי הנושא אל המוח", "List & clean up":"רשימה וניקוי",
    "See everything in a list; delete or move what you don't want":"הצגת הכול ברשימה, ומחיקה או העברה של מה שמיותר", "Switch between the map and the 3D view":"מעבר בין המפה לתצוגה התלת-ממדית", "Light size":"גודל האורות", "Glow":"זוהר", "solid":"יציב", "learning":"בלמידה", "shaky":"לא יציב", "untested":"לא נבדק",
    "Solid":"יציב", "Learning":"בלמידה", "Shaky":"לא יציב", "fact · ■ concept · ▲ mistake · ◆ lesson · ▪ source · ★ deadline · ⬡ course":"עובדה · ■ מושג · ▲ טעות · ◆ שיעור · ▪ מקור · ★ מועד · ⬡ קורס", "in 2+ courses":"ביותר מקורס אחד",
    "Click a circle or a dot to see what it is and how well you know it.":"לחיצה על עיגול או נקודה מראה מה זה ועד כמה זה יושב טוב.", "My memory":"הזיכרון שלי", "+{n} more":"עוד {}", "More ideas":"עוד רעיונות", "Ideas":"רעיונות", "Back to all subjects":"חזרה לכל הנושאים", "How well you know it":"עד כמה זה יושב טוב", "Blue dots on the way to a subject are your latest lessons.":"הנקודות הכחולות בדרך לנושא הן השיעורים האחרונים שלך.", "Small dots are facts. Point at one to read it.":"הנקודות הקטנות הן עובדות. מצביעים על אחת כדי לקרוא אותה.", "Map":"מפה", "What the colours mean":"מה אומרים הצבעים", "Facts":"עובדות", "Concepts":"מושגים", "Mistakes":"טעויות", "Lessons":"שיעורים", "Sources":"מקורות", "Deadlines":"מועדים", "Subjects":"נושאים",
    "Units":"יחידות", "Unit":"יחידה", "unit":"יחידה", "Ideas in it":"הרעיונות בה", "In unit":"ביחידה", "Comes before":"באה לפני", "Comes after":"באה אחרי", "current":"נוכחית", "Fact":"עובדה", "Concept":"מושג", "Mistake":"טעות", "Lesson":"שיעור", "Source":"מקור", "Deadline":"מועד", "Shared":"משותף", "Mistake you made":"טעות שלך", "Source (file / web)":"מקור (קובץ או אתר)", "Not tied to a subject":"לא משויך לנושא", "Other kinds of memory":"סוגי זיכרון אחרים",
    "{n} facts · {n} concepts · {n} mistakes caught · {n} lessons · {n} sources":"{} עובדות · {} מושגים · {} טעויות שנתפסו · {} שיעורים · {} מקורות", "{n} reasoning chains · {n} facts shared across subjects":"{} שרשראות היגיון · {} עובדות משותפות לכמה נושאים", "Nothing matches that search.":"אין תוצאות לחיפוש הזה.", "Nothing here yet.":"אין כאן כלום עדיין.",
    "Your memory fills up as you learn: facts that land in lessons, how well you hold each concept, mistakes caught, lessons, and sources, all linked in one graph.":"הזיכרון מתמלא תוך כדי לימוד: עובדות מהשיעורים, רמת השליטה בכל מושג, טעויות שנתפסו, שיעורים ומקורות, הכול מקושר בגרף אחד.", "You can also":"אפשר גם", "import course files":"לייבא קובצי קורס", "to seed it.":"כדי להתחיל.",
    "Practise {n} selected":"תרגול {} שנבחרו", "see and fix what's filed here":"הצגה ותיקון של מה ששויך לכאן", "needed for":"נדרש עבור", "recalled {n} memories for “{}”":"נשלפו {} זיכרונות עבור „{}”", "Leads to":"מוביל אל", "Because of":"בגלל", "About":"על", "Facts about it":"עובדות על זה", "Mistakes caught":"טעויות שנתפסו", "About concept":"על המושג",
    "Needed for":"נדרש עבור", "Builds on":"נשען על", "Builds on:":"נשען על:", "Taught":"נלמד", "Taught in lesson":"נלמד בשיעור", "Practised":"תורגל", "Practised in lesson":"תורגל בשיעור", "From source":"מתוך מקור", "Facts from it":"עובדות ממנו", "Tests":"בודק", "On deadline":"במועד", "Covers":"מכסה",
    "Move whole lesson to…":"העברת כל השיעור אל…", "{n} memories, grouped by where they came from. Tick what doesn't belong here and move it.":"{} זיכרונות, מקובצים לפי המקור. אפשר לסמן מה שלא שייך לכאן ולהעביר.", "No memories in this subject yet. They appear as you study with it selected, or when you import its files.":"אין עדיין זיכרונות בנושא הזה. הם מופיעים כשלומדים בו או כשמייבאים את הקבצים שלו.",
    "{n} selected":"{} נבחרו", "keeps the memory, just not in this subject":"הזיכרון נשמר, רק לא בנושא הזה", "Moved {n} to {}":"{} הועברו אל {}", "Removed {n} from {}":"{} הוסרו מ-{}", "Move {} to the trash?":"להעביר {} לאשפה?", "Moved the lesson and {n} memories to {}":"השיעור ו-{} זיכרונות הועברו אל {}", "mistake caught":"טעות שנתפסה", "Why it holds":"למה זה נכון",
    "lesson":"שיעור", "Where you met it":"איפה זה הופיע", "not part of this subject":"לא חלק מהנושא הזה", "Move to subject…":"העברה לנושא…", "Also belongs to…":"שייך גם אל…", "Teach me this":"ללמד אותי את זה", "Why is this true?":"למה זה נכון?", "How well you hold it":"רמת השליטה שלך", "mastery {}":"שליטה {}", "Not tested yet":"עוד לא נבדק", "Practice":"תרגול",
    "Check if I still think this":"לבדוק אם אני עדיין חושב/ת כך", "Next: {}":"הבא: {}", "Wrong subject?":"נושא לא נכון?", "Move this lesson and what it taught to…":"העברת השיעור ומה שנלמד בו אל…", "Open this lesson":"פתיחת השיעור", "Quick recap quiz":"חידון חזרה קצר", "open page":"פתיחת הדף", "Teach me what's in it":"ללמד אותי מה יש בו", "Plan for this":"לתכנן לקראת זה",
    "In practice set":"בסט התרגול", "Practice set":"סט תרגול", "Do something with it":"מה עושים עם זה", "Moved to the trash":"הועבר לאשפה", "Import failed":"הייבוא נכשל", "All files already imported ✓":"כל הקבצים כבר יובאו ✓", "Reading {n}/{n}… {}":"קורא {}/{}… {}",
    // questions
    "Done":"סיום", "Modes for this chat":"מצבי לימוד לשיחה הזו", "Choose the modes of this chat":"בחירת מצבי הלימוד של השיחה", "Pick up to 4. The first one leads, and the tutor brings in the others when they fit.":"אפשר לבחור עד 4. הראשון מוביל, והמורה משלב את האחרים כשהם מתאימים.",
    "leads":"מוביל", "That's 4 already. Remove one first.":"כבר נבחרו 4. קודם מסירים אחד.", "Could not change the modes":"לא הצלחנו לשנות את מצבי הלימוד",
    "Before we start":"לפני שמתחילים", "What do you want from it?":"מה רוצים להשיג?", "(pick any)":"(אפשר לבחור כמה)", "Something else? Write it here (optional)":"משהו אחר? אפשר לכתוב כאן (לא חובה)", "How do you want to start?":"איך מתחילים?",
    "Quick check first":"קודם בדיקה קצרה", "2 to 6 short questions, so we skip what you know":"2 עד 6 שאלות קצרות, כדי לדלג על מה שכבר ידוע", "Short overview first, then the check":"קודם הסבר קצר, ואז הבדיקה", "The big picture in a minute, then the questions":"התמונה הגדולה בדקה, ואחריה השאלות",
    "Skip the questions, start teaching":"בלי שאלות, מתחילים ללמוד", "Straight to a lesson plan from the basics":"ישר לתוכנית שיעור מהבסיס", "The right answer":"התשובה הנכונה", "Why":"למה",
    "Where are you?":"איפה אנחנו?", "Predict first":"קודם מנחשים", "Check":"בדיקה", "Review":"חזרה", "Coding question":"שאלת קוד", "Question":"שאלה", "Your answer… (∑ or Ctrl+M for equations)":"התשובה שלך… (∑ או Ctrl+M למשוואות)", "Why do you think so? What were you unsure about?":"למה? ובמה לא היה ביטחון?", "Your reasoning":"דרך החשיבה שלך",
    "(messy is fine: this is what I learn the most from)":"(מותר מבולגן: מזה אני לומד הכי הרבה)", "How sure are you?":"כמה זה בטוח?", "guess":"ניחוש", "unsure":"לא בטוח", "fairly sure":"די בטוח", "certain":"בטוח לגמרי", "sure":"בטוח", "not quite":"לא בדיוק", "correct":"נכון", "number":"מספר", "Answered":"נענה", "Running…":"מריץ…", "Run tests":"הרצת בדיקות", "Run":"הרצה",
    "Pick an option first":"קודם בוחרים תשובה", "Write an answer first":"קודם כותבים תשובה", "Enter a number":"צריך להזין מספר", "saved, graded when you submit":"נשמר. הבדיקה תתבצע בהגשה", "{n}/{n} covered":"{}/{} הושלמו", "Goal reached":"המטרה הושגה", "Continue this homework":"להמשיך במטלה הזו", "Plan this with the homework agent":"לתכנן את זה עם סוכן שיעורי הבית",
    "Mock exam":"מבחן לדוגמה", "Submit exam":"הגשת המבחן", "{n}/{n} answered":"נענו {}/{}", "Submit the exam now? Unanswered questions get 0.":"להגיש את המבחן עכשיו? שאלות בלי תשובה יקבלו 0.",
    "Given":"נתון", "Find {}":"למצוא {}", "find":"למצוא", "line":"שורה", "Enter = new line ·":"Enter = שורה חדשה ·", "power · type":"חזקה · אפשר להקליד", "… · ⌨ for the math keyboard":"… · ⌨ למקלדת מתמטית", "Hint":"רמז", "Next hint":"הרמז הבא", "No more hints":"אין עוד רמזים", "Submit working":"הגשת הפתרון", "I'm stuck on this line":"נתקעתי בשורה הזו", "remove line":"הסרת השורה",
    "not yet":"עדיין לא", "Write at least one line or the final answer":"צריך לכתוב לפחות שורה אחת או את התשובה הסופית", "your formula":"הנוסחה שלך", "Arrange the code":"לסדר את הקוד", "Fill in the code":"להשלים את הקוד", "Predict the output":"לנחש את הפלט", "Run it":"הרצה", "Actual output":"הפלט בפועל", "{n}/{n} lines in the right place":"{}/{} שורות במקום הנכון",
    "Blocks":"בלוקים", "Your program":"התוכנית שלך", "drag blocks here":"אפשר לגרור בלוקים לכאן", "drag sideways or use ⇤ ⇥ to indent":"גרירה הצידה או ⇤ ⇥ להזחה", "back to blocks":"חזרה לבלוקים", "Drag some blocks into your program first":"קודם גוררים כמה בלוקים אל התוכנית", "Fill in the blanks first":"קודם משלימים את החסר", "your predicted output, line by line":"הפלט שלדעתך יתקבל, שורה אחר שורה",
    "Why?":"למה?", "(trace it step by step)":"(לעקוב צעד אחר צעד)", "Write your prediction first":"קודם כותבים ניחוש",
    // circuits, sketch, equations, calculator
    "open in the lab":"פתיחה במעבדה", "Circuit lab":"מעבדת מעגלים", "draw a circuit, run it, then 💬 Ask the tutor to send it here":"משרטטים מעגל, מריצים, ואז 💬 Ask the tutor כדי לשלוח אותו לכאן", "Sketch":"סקיצה", "circuits, optics setups, diagrams, handwritten math. Attached to your next message as an image.":"מעגלים, מערכות אופטיות, תרשימים ומתמטיקה בכתב יד. הסקיצה תצורף כתמונה להודעה הבאה.", "Attach sketch":"צירוף הסקיצה",
    "Pen":"עט", "Eraser":"מחק", "Line":"קו", "Arrow":"חץ", "Text":"טקסט", "Text label (click)":"תווית טקסט (לחיצה)", "Optical axis (click)":"ציר אופטי (לחיצה)", "Object / image arrow (drag up or down from the axis)":"חץ עצם או דמות (גרירה מהציר למעלה או למטה)", "Ray (drag; hold Shift for horizontal)":"קרן (גרירה; Shift לקרן אופקית)", "Virtual ray, dashed (drag)":"קרן מדומה, מקווקוות (גרירה)",
    "Converging lens (drag to set its size)":"עדשה מרכזת (גרירה לקביעת הגודל)", "Diverging lens (drag)":"עדשה מפזרת (גרירה)", "Concave mirror (drag)":"מראה קעורה (גרירה)", "Convex mirror (drag)":"מראה קמורה (גרירה)", "Plane mirror (drag)":"מראה מישורית (גרירה)", "Aperture stop (drag)":"צמצם (גרירה)", "Screen (drag)":"מסך (גרירה)", "Focal point: click, then name it (F, F′, C…)":"נקודת מוקד: לוחצים ונותנים שם (F, F′, C…)", "Line width":"עובי הקו", "Label (F, F′, C, 2F…)":"תווית (F, F′, C, 2F…)",
    "Equation":"משוואה", "type naturally:":"פשוט להקליד:", "fraction":"שבר", "power":"חזקה", "subscript":"אינדקס", "on its own line (display)":"בשורה נפרדת", "Insert ⏎":"הוספה ⏎", "Basics":"בסיס", "Greek":"יוונית", "Calculus":"חשבון אינפיניטסימלי", "Vectors & matrices":"וקטורים ומטריצות", "Logic & sets":"לוגיקה וקבוצות",
    "Calculator":"מחשבון", "Parts":"רכיבים", "Angle unit for sin/cos/tan and their inverses (Ctrl+D)":"יחידת הזווית ל-sin/cos/tan ולהופכיות (Ctrl+D)", "any value: 5k, 4321 Ω, 3.3 nF…":"כל ערך: 5k, 4321 Ω, 3.3 nF…", "nearest standard values and resistor colour bands":"הערכים התקניים הקרובים וצבעי הנגד", "chat":"לצ'אט", "Units work everywhere:":"יחידות עובדות בכל מקום:", "SPICE suffixes:":"סיומות SPICE:", "click to insert":"לחיצה להוספה",
    // terms, phone, moodle
    "Terms · עברית ↔ English":"מונחים · עברית ↔ English", "So Hebrew lectures and English textbooks line up: the tutor uses these words, and adds new ones as you go.":"כדי שהרצאות בעברית וספרים באנגלית ידברו באותה שפה: המורה משתמש במילים האלה ומוסיף חדשות תוך כדי.", "Add":"הוספה", "No match.":"אין התאמה.", "No terms yet. Add a pair below, or ask the tutor “what's this called in English?”":"אין עדיין מונחים. אפשר להוסיף זוג למטה, או לשאול את המורה „איך קוראים לזה באנגלית?”",
    "Phone buddy":"עוזר בטלפון", "not set up":"לא הוגדר", "Checking the token…":"בודק את הקוד…", "@{} · paired ✓":"@{} · מחובר ✓", "@{} · waiting to pair":"@{} · ממתין לחיבור",
    "Your Moodle address, e.g. https://moodle.example.edu":"כתובת ה-Moodle שלך, למשל https://moodle.example.edu", "Username":"שם משתמש", "Password":"סיסמה", "Paste a token":"הדבקת קוד גישה", "Waiting for the sign-in… (click Open when Chrome asks)":"ממתין להתחברות… (כש-Chrome שואל, לוחצים על פתיחה)", "Waiting… ({})":"ממתין… ({})", "Connected ✓":"מחובר ✓", "Didn't hear back. Try again, or paste the link below.":"לא התקבלה תשובה. אפשר לנסות שוב, או להדביק את הקישור למטה.",
    "Connecting…":"מתחבר…", "Connect":"חיבור", "Disconnect":"ניתוק", "Sign in":"התחברות", "Sync now":"סנכרון עכשיו", "Loading your Moodle courses…":"טוען את הקורסים מ-Moodle…", "Reconnect":"חיבור מחדש", "don't sync":"לא לסנכרן", "new course “{}”":"קורס חדש „{}”", "Not synced yet":"עוד לא סונכרן", "Syncing…":"מסנכרן…", "Last sync {}":"סנכרון אחרון {}",
    // flashcards, plan
    "Flashcards":"כרטיסיות", "Space: show · 1–4: grade":"רווח: הצגה · 1–4: דירוג", "{n} due · {n} cards":"{} לחזרה · {} כרטיסיות", "{n} left":"נשארו {}", "Nothing due right now.":"אין כרגע מה לחזור.", "Ask the tutor for":"אפשר לבקש מהמורה", "to make cards from what you've learned.":"כדי ליצור כרטיסיות ממה שנלמד.", "Show answer (space)":"הצגת התשובה (רווח)", "Again":"שוב", "Hard":"קשה", "Good":"טוב", "Easy":"קל",
    "you know it":"ידוע", "you are here":"כאן אנחנו", "covered":"הושלם", "up next":"הבא בתור", "later":"אחר כך", "your mastery: {}":"השליטה שלך: {}", "Looks good, let's start":"נראה טוב, מתחילים", "Change something":"לשנות משהו", "{n} of {n} covered":"הושלמו {} מתוך {}", "Hide map":"הסתרת המפה", "Map changes:":"שינויים במפה:", "Foundation":"יסוד", "Station":"תחנה", "Goal":"מטרה",
    "I already know this":"את זה כבר למדתי", "Actually, teach me this":"בעצם, כדאי ללמוד את זה", "Teach this next":"ללמוד את זה עכשיו", "Why do I need this?":"למה צריך את זה?",
    // agents
    "Which agent runs your tutor?":"איזה סוכן מפעיל את המורה?", "the teaching system, brain and tools stay the same":"שיטת הלימוד, המוח והכלים נשארים אותו דבר", "Model":"מודל", "leave empty for the agent's default":"ריק = ברירת המחדל של הסוכן", "leave empty for the agent's default ({})":"ריק = ברירת המחדל של הסוכן ({})", "Default effort":"מאמץ ברירת מחדל", "Low":"נמוך", "Medium":"בינוני", "High":"גבוה", "XHigh":"גבוה מאוד", "Max":"מרבי", "Effort":"מאמץ",
    "Show the model's thinking":"הצגת דרך החשיבה של המודל", "a summary of its reasoning, where the agent provides one (not Gemini CLI)":"סיכום של החשיבה, אם הסוכן מספק אותו (לא ב-Gemini CLI)", "Endpoint":"שרת מודל", "Preset":"הגדרה מוכנה", "Base URL":"כתובת בסיס", "API key env var":"משתנה סביבה למפתח API", "empty for local models":"ריק למודלים מקומיים", "e.g. qwen3:14b":"למשל qwen3:14b", "Your agent's command":"הפקודה של הסוכן שלך", "Command":"פקודה",
    "Web research":"חיפוש ברשת", "On: tutor can search & read the web":"פועל: המורה יכול לחפש ולקרוא ברשת", "Off: your files and brain only":"כבוי: רק הקבצים והמוח שלך", "Search with":"חיפוש באמצעות", "Automatic (Tavily/Brave key if set, else DuckDuckGo)":"אוטומטי (Tavily או Brave אם יש מפתח, אחרת DuckDuckGo)", "DuckDuckGo (no key)":"DuckDuckGo (בלי מפתח)", "Agent's own search":"החיפוש של הסוכן עצמו", "Also use it (Claude Code, Codex, Gemini)":"להשתמש גם בו (Claude Code, Codex, Gemini)", "Don't use it":"לא להשתמש",
    "Background brain work":"עבודת מוח ברקע", "Extract knowledge with":"הפקת ידע באמצעות", "the same agent":"אותו סוכן", "Use this agent":"שימוש בסוכן הזה", "Model & effort · this conversation":"מודל ומאמץ · בשיחה הזו", "agent's default":"ברירת המחדל של הסוכן", "Default · {}":"ברירת מחדל · {}", "This agent has no effort setting":"לסוכן הזה אין הגדרת מאמץ", "Lower = faster and uses less of your plan. Raise it for hard proofs and debugging.":"נמוך = מהיר יותר וצורך פחות מהמנוי. כדאי להעלות להוכחות קשות ולאיתור באגים.", "model name, e.g. gpt-5.5-codex":"שם מודל, למשל gpt-5.5-codex", "Set":"אישור",
    "Couldn't change it":"השינוי לא הצליח", "Couldn't switch":"המעבר לא הצליח", "Could not switch":"המעבר לא הצליח", "Switching…":"מחליף…", "Switched to {}":"עברנו אל {}", "Switched to {} · it has the whole conversation so far":"עברנו אל {} · כל השיחה עד עכשיו אצלו", "This conversation now uses {}":"השיחה הזו משתמשת עכשיו ב-{}", "Which agent answers here":"איזה סוכן עונה כאן", "Agent · this conversation":"סוכן · בשיחה הזו", "Signed in":"מחובר", "Not signed in yet":"עוד לא מחובר",
    "Coding agent (CLI) · subscription":"סוכן קוד (CLI) · מנוי", "Coding agent (CLI) · Google account":"סוכן קוד (CLI) · חשבון Google", "Coding agent (CLI) · your own command":"סוכן קוד (CLI) · פקודה שלך", "Model server · local or API key":"שרת מודל · מקומי או מפתח API", "Model API · pay as you go":"ממשק מודל · תשלום לפי שימוש", "your Claude plan":"מנוי Claude שלך", "your ChatGPT plan":"מנוי ChatGPT שלך", "your Google account":"חשבון Google שלך", "the agent's own account":"החשבון של הסוכן עצמו", "local model or API key":"מודל מקומי או מפתח API", "pay as you go":"תשלום לפי שימוש", "Custom agent":"סוכן מותאם אישית", "Anthropic API key":"מפתח API של Anthropic", "OpenAI-compatible endpoint":"שרת תואם OpenAI",
    "data/profile.yaml: applies from your next message":"data/profile.yaml: חל מההודעה הבאה",
    // a page the tutor mentioned
    "Page from your files":"עמוד מהקבצים שלך", "Page {n} of {n}":"עמוד {} מתוך {}", "Previous page":"העמוד הקודם", "Next page":"העמוד הבא", "Whole file":"הקובץ המלא", "Quiz me on this page":"לבחון אותי על העמוד", "Hides the page and asks you about it, so you remember it yourself":"מסתיר את העמוד ושואל אותך עליו, כדי שהתשובה תגיע מהזיכרון", "This file is no longer here.":"הקובץ כבר לא כאן.", "This kind of file can't be shown here. Open the whole file instead.":"אי אפשר להציג כאן קובץ כזה. אפשר לפתוח את הקובץ המלא.",
    // plan usage
    "Plan usage":"ניצול המנוי", "5-hour limit":"מגבלת 5 שעות", "{n}-hour limit":"מגבלת {} שעות", "Weekly limit":"מגבלה שבועית", "{n}% left":"נשארו {}%", "{n}% used":"נוצלו {}%", "resets":"מתאפס",
    // library
    "Drop files here":"אפשר לגרור לכאן קבצים", "or click to choose. PDFs, notes or photos, up to 30 MB each":"או ללחוץ כדי לבחור. קובצי PDF, סיכומים או תמונות, עד 30 MB לקובץ", "Adding…":"מוסיף…", "Open a subject first, then drop the files there":"קודם פותחים נושא, ואז גוררים אליו את הקבצים", "Folders can't be added. Drop the files inside them":"אי אפשר להוסיף תיקיות. אפשר לגרור את הקבצים שבתוכן", "Larger than 30 MB: {}":"גדול מ-30 MB: {}",
    "Replace files you already have?":"להחליף קבצים שכבר קיימים?", "Replace them":"להחליף", "The old versions aren't kept.":"הגרסאות הישנות לא נשמרות.", "Keep the old ones":"להשאיר את הישנים", "Only files with new names are added.":"יתווספו רק קבצים עם שם חדש.",
    "Subjects & files":"נושאים וקבצים", "Sessions":"שיחות", "Agents":"סוכנים", "Trash":"אשפה", "Backup":"גיבוי", "That didn't work":"זה לא עבד", "That didn't work. Try again.":"זה לא עבד. אפשר לנסות שוב.", "Restored":"שוחזר", "Restored “{}”":"„{}” שוחזר", "Moved {} to the trash":"{} הועברו לאשפה", "It goes to the trash, so you can undo it.":"זה עובר לאשפה, אז אפשר להתחרט.",
    "1 session":"שיחה אחת", "{n} sessions":"{} שיחות", "1 fact":"עובדה אחת", "{n} facts":"{} עובדות", "1 item":"פריט אחד", "{n} items":"{} פריטים", "1 memory":"זיכרון אחד", "{n} memories":"{} זיכרונות", "1 concept":"מושג אחד", "{n} concepts":"{} מושגים", "{n} message":"הודעה אחת", "{n} messages":"{} הודעות", "{n} picture page":"עמוד תמונה אחד", "{n} picture pages":"{} עמודי תמונה",
    "Delete this session?":"למחוק את השיחה?", "Delete {n} sessions?":"למחוק {} שיחות?", "Delete the conversation, keep what I learned":"למחוק את השיחה ולשמור את מה שנלמד", "{} stay in the brain.":"{} נשארות במוח.", "Nothing was saved to the brain from it.":"שום דבר ממנה לא נשמר במוח.", "Delete the conversation and what it taught":"למחוק את השיחה ואת מה שנלמד בה", "Memories that came only from it are removed too.":"גם זיכרונות שהגיעו רק ממנה יוסרו.",
    "No subjects yet. You don't need one to study, but they keep files and memory together.":"אין עדיין נושאים. אפשר ללמוד גם בלי, אבל הם שומרים קבצים וזיכרון ביחד.", "not a text file":"לא קובץ טקסט", "in memory":"בזיכרון", "Changed: read again":"השתנה: לקרוא שוב", "Read into memory":"קריאה לזיכרון", "{n} concepts tracked":"{} מושגים במעקב", "Sessions you started without picking a subject, and anything saved from them.":"שיחות שהתחילו בלי לבחור נושא, וכל מה שנשמר מהן.",
    "Runs on this computer; your files aren't sent anywhere":"פועל במחשב הזה. הקבצים לא נשלחים לשום מקום", "Search by meaning too ({n} MB download)":"חיפוש גם לפי משמעות (הורדה של {} MB)", "For search by meaning:":"לחיפוש לפי משמעות:", "Your background agent looks at each page once and writes down what it shows. Uses a little of your plan.":"סוכן הרקע מסתכל על כל עמוד פעם אחת וכותב מה רואים בו. צורך מעט מהמנוי.", "Describe {}":"לתאר {}", "Changed":"שונה", "note by the tutor":"סיכום של המורה",
    "No files here. Add PDFs, notes or photos and the tutor can teach from them.":"אין כאן קבצים. אפשר להוסיף קובצי PDF, סיכומים או תמונות, והמורה ילמד מהם.", "Move {}":"העברת {}", "Move…":"העברה…", "Delete {}":"מחיקת {}", "Attached in chats":"צורפו בצ'אטים", "Attached":"צורף", "Chat":"צ'אט", "Only the chat they were attached in can use these.":"רק הצ'אט שאליו צורפו יכול להשתמש בהם.", "same content as":"אותו תוכן כמו", "added":"נוסף", "None yet.":"אין עדיין.", "Added {} to {}":"{} נוספו אל {}",
    "Start a session without a subject first":"קודם מתחילים שיחה ללא נושא", "Moved":"הועבר", "Moved {}":"הועברו {}", "Delete this file?":"למחוק את הקובץ?", "Delete the file, keep what I learned from it":"למחוק את הקובץ ולשמור את מה שנלמד ממנו", "Delete the file and its facts":"למחוק את הקובץ ואת העובדות שלו", "Facts you also met elsewhere are kept.":"עובדות שהופיעו גם במקום אחר נשמרות.", "Rename subject":"שינוי שם הנושא", "Delete “{}”?":"למחוק את „{}”?", "Its {} and progress go to the trash. Its {} stay, without a subject.":"{} וההתקדמות עוברים לאשפה. {} נשארות, ללא נושא.", "{} stay in the brain, not tied to a subject.":"{} נשארות במוח, בלי שיוך לנושא.",
    "Delete it, keep what I learned":"למחוק ולשמור את מה שנלמד", "Delete it and what I learned in it":"למחוק יחד עם מה שנלמד בו", "Facts that also belong to another subject are kept.":"עובדות ששייכות גם לנושא אחר נשמרות.", "Moved “{}” to the trash":"„{}” הועבר לאשפה", "Find a session, subject or agent…":"חיפוש שיחה, נושא או סוכן…", "Session":"שיחה", "Agent and model":"סוכן ומודל", "Messages":"הודעות", "Last used":"שימוש אחרון", "Last active":"פעילות אחרונה", "Last":"אחרון", "Recorded from this version on":"נרשם החל מהגרסה הזו", "not recorded":"לא נרשם",
    "Search your memory…":"חיפוש בזיכרון…", "All kinds":"כל הסוגים", "Not tested":"לא נבדק", "Not linked to anything":"לא מקושר לכלום", "Newest first":"החדש קודם", "Oldest first":"הישן קודם", "Weakest first":"החלש קודם", "Move facts":"העברת עובדות", "Move facts to…":"העברת עובדות אל…", "from {}":"מתוך {}", "See it in the brain":"הצגה במוח", "Show more ({n})":"להציג עוד ({})", "Select some facts first":"קודם בוחרים עובדות",
    "default tutor":"מורה ברירת המחדל", "this conversation":"השיחה הזו", "saves knowledge in the background":"שומר ידע ברקע", "the agent's own default":"ברירת המחדל של הסוכן", "Can also run":"יכול להריץ גם", "no recorded sessions":"אין שיחות רשומות", "Change the default agent and settings":"שינוי סוכן ברירת המחדל וההגדרות", "File":"קובץ", "Deleted things stay here until you empty the trash.":"מה שנמחק נשאר כאן עד לריקון האשפה.", "Empty the trash":"ריקון האשפה", "Empty trash":"ריקון האשפה", "What":"מה", "Deleted":"נמחק", "The trash is empty.":"האשפה ריקה.", "Delete {} forever?":"למחוק {} לתמיד?", "this":"את זה", "This can't be undone.":"אי אפשר לבטל את זה.", "Delete forever":"מחיקה לתמיד",
    // backup
    "Back up to Google Drive":"גיבוי ל-Google Drive", "Saves your subjects, sessions, memory and progress to your own Drive once a week while UniHarness is open. Each backup replaces the previous one, which goes to Drive's trash. It can only see files it creates there. Sign-ins and API keys are never included.":"שומר פעם בשבוע את הנושאים, השיחות, הזיכרון וההתקדמות ב-Drive שלך, כש-UniHarness פתוח. כל גיבוי מחליף את הקודם, שעובר לאשפה של Drive. UniHarness רואה שם רק קבצים שיצר בעצמו. פרטי התחברות ומפתחות API לא נכללים אף פעם.",
    "Connect Google Drive":"חיבור Google Drive", "Open Google's page again":"פתיחת הדף של Google שוב", "Finish in the tab that opened. This page updates by itself.":"יש לסיים בלשונית שנפתחה. הדף הזה מתעדכן לבד.", "Google Drive isn't set up in this copy of UniHarness yet. You can still back up to a folder with":"Google Drive עוד לא הוגדר בעותק הזה של UniHarness. אפשר לגבות לתיקייה בעזרת", "Last backup: {}":"גיבוי אחרון: {}", "No backup yet.":"אין גיבוי עדיין.", "The last backup failed: {}":"הגיבוי האחרון נכשל: {}", "Backup: {}":"גיבוי: {}",
    "Back up now":"לגבות עכשיו", "Every week while UniHarness is open":"פעם בשבוע, כש-UniHarness פתוח", "Encrypted with your passphrase before upload.":"מוצפן במשפט הסיסמה שלך לפני ההעלאה.", "Not encrypted: anyone who can open your Drive can read it.":"לא מוצפן: מי שיכול לפתוח את ה-Drive שלך יכול לקרוא אותו.", "Change passphrase":"החלפת משפט הסיסמה", "Encrypt with a passphrase":"הצפנה עם משפט סיסמה", "Stop encrypting":"הפסקת ההצפנה", "Backups in your Drive":"הגיבויים ב-Drive שלך", "Loading…":"טוען…", "Disconnect Google Drive":"ניתוק Google Drive",
    "Backing up…":"מגבה…", "Backed up":"הגיבוי הושלם", "Encrypt your backups":"הצפנת הגיבויים", "You'll need this passphrase to restore on another computer. If you lose it, nobody can open these backups. Backups already in Drive don't change.":"צריך את משפט הסיסמה כדי לשחזר במחשב אחר. אם הוא יאבד, אף אחד לא יוכל לפתוח את הגיבויים האלה. גיבויים שכבר ב-Drive לא ישתנו.", "Passphrase":"משפט סיסמה", "Passphrase again":"משפט הסיסמה שוב", "Type it again":"להקליד שוב", "Use at least 8 characters.":"צריך לפחות 8 תווים.", "They don't match.":"הם לא זהים.",
    "Disconnect Google Drive?":"לנתק את Google Drive?", "Weekly backups stop. The backups already in your Drive stay there.":"הגיבוי השבועי ייפסק. הגיבויים שכבר ב-Drive יישארו שם.", "This computer":"המחשב הזה", "Another copy":"עותק אחר", "Restore this backup?":"לשחזר את הגיבוי הזה?", "It replaces your subjects, sessions and memory the next time UniHarness starts. What you have now is kept in a separate folder.":"הוא יחליף את הנושאים, השיחות והזיכרון בהפעלה הבאה של UniHarness. מה שיש עכשיו יישמר בתיקייה נפרדת.", "Downloading…":"מוריד…", "Passphrase for this backup":"משפט הסיסמה של הגיבוי הזה", "The one you chose when it was made.":"זה שנבחר כשהגיבוי נוצר.",
    "Your backup is ready to restore":"הגיבוי מוכן לשחזור", "Close UniHarness and start it again to finish. What you have now is moved to a":"כדי לסיים, סוגרים את UniHarness ומפעילים מחדש. מה שיש עכשיו עובר לתיקיית", "folder inside your data folder, not deleted.":"בתוך תיקיית הנתונים, ולא נמחק.", "Don't restore":"לא לשחזר",
    "Your Google Drive is full.":"ה-Google Drive שלך מלא.", "Couldn't reach Google Drive.":"אין גישה ל-Google Drive.", "Google Drive was disconnected. Connect it again.":"Google Drive התנתק. צריך לחבר אותו שוב.", "Wrong passphrase.":"משפט הסיסמה שגוי.", "This backup needs its passphrase.":"צריך את משפט הסיסמה של הגיבוי הזה.",
    // Moodle, phone, brain key and library details
    "Coding agent (CLI)":"סוכן קוד (CLI)", "subscription":"מנוי", "Google account":"חשבון Google", "your own command":"פקודה שלך", "Model server":"שרת מודל", "local or API key":"מקומי או מפתח API", "Model API":"ממשק מודל",
    "Agent for this conversation":"הסוכן לשיחה הזו", "Default agent & settings…":"סוכן ברירת המחדל והגדרות…", "Logged in using ChatGPT":"מחובר עם ChatGPT", "Not installed: {}":"לא מותקן: {}", "Give a command template, e.g. {}":"צריך לתת תבנית פקודה, למשל {}", "ANTHROPIC_API_KEY is not set":"ANTHROPIC_API_KEY לא מוגדר", "ANTHROPIC_API_KEY is set":"ANTHROPIC_API_KEY מוגדר", "Ollama (local)":"Ollama (מקומי)", "LM Studio (local)":"LM Studio (מקומי)", "Your flashcards, deadlines and tutor in Telegram: review on the bus, get one gentle nudge a day when something's due, ask quick questions. It runs from this computer; the bot only ever talks to you.":"הכרטיסיות, המועדים והמורה ב-Telegram: חזרה באוטובוס, תזכורת עדינה אחת ביום כשיש מה לחזור, ושאלות קצרות. פועל מהמחשב הזה, והבוט מדבר רק איתך.", "In Telegram, open":"ב-Telegram פותחים את", "→ send":"← שולחים", "→ pick any name. It gives you a token like":"← בוחרים שם כלשהו. מתקבל קוד כמו", "Paste it here:":"מדביקים אותו כאן:", "Daily nudge at":"תזכורת יומית בשעה", "Set up":"הגדרה", "Connect once and UniHarness pulls your lecture files, homework and deadlines from Moodle every few hours, through Moodle's official app API.":"מתחברים פעם אחת, ו-UniHarness מושך מ-Moodle כל כמה שעות קובצי הרצאות, שיעורי בית ומועדים, דרך הממשק הרשמי של האפליקציה.", "Sign in with your university":"התחברות דרך האוניברסיטה", "Username & password":"שם משתמש וסיסמה", "Token":"קוד גישה", "Click the button: Moodle opens in a new tab (sign in with your university account if asked).":"לוחצים על הכפתור: Moodle נפתח בלשונית חדשה (מתחברים עם חשבון האוניברסיטה אם צריך).", "Chrome asks":"Chrome שואל", ": click":": לוחצים על", ". That hands the app key back to UniHarness.":". כך המפתח חוזר ל-UniHarness.", "This window connects by itself.":"החלון הזה מתחבר לבד.", "Chrome didn't ask, or you're not on Linux? Paste the link instead":"Chrome לא שאל, או שזה לא Linux? אפשר להדביק את הקישור", "After signing in, the browser tries to open a":"אחרי ההתחברות הדפדפן מנסה לפתוח קישור", "link. Copy it (Chrome: DevTools → Network before clicking) and paste it here.":". מעתיקים אותו (ב-Chrome: DevTools ואז Network לפני הלחיצה) ומדביקים כאן.", "EE / signals":"חשמל ואותות", "thin":"דק", "pen":"עט", "marker":"טוש", "(milli needs a unit:":"(מילי צריך יחידה:", "stores;":"שומר;", "is parallel;":"חיבור במקביל;", "Angles: RAD/DEG switch at the top (Ctrl+D). Writing":"זוויות: מתג RAD/DEG למעלה (Ctrl+D). כתיבה של", "overrides it.":"גוברת עליו.", "Constants: c, q, k_B, eps0, mu0, h, g, V_T.":"קבועים: c, q, k_B, eps0, mu0, h, g, V_T.", "Left-click: rotate, Mouse-wheel/middle-click: zoom, Right-click: pan":"לחצן שמאלי: סיבוב, גלגלת: זום, לחצן ימני: הזזה", "Colour = subject":"צבע = נושא", "(click to fly there)":"(לחיצה כדי לעוף לשם)", "Brightness = how well you know it":"בהירות = רמת השליטה", "Size and lines":"גודל וקווים", "Bigger dots have more connections. Lines inside a subject join facts (\"because\", \"needed for\"). A faint line between subjects is an idea they share.":"לנקודות גדולות יש יותר קשרים. קווים בתוך נושא מחברים עובדות (\"בגלל\", \"נדרש עבור\"). קו חלש בין נושאים הוא רעיון משותף.", "Stored on this computer: {}":"נשמר במחשב הזה: {}", "sessions":"שיחות", "memory":"זיכרון", "presentations":"מצגות", "agent work folders":"תיקיות עבודה של סוכנים", "search index":"אינדקס חיפוש", "trash":"אשפה", "New session here":"שיחה חדשה כאן", "Add files":"הוספת קבצים", "Files":"קבצים", "What you learned":"מה שנלמד", "See and clean up these memories":"הצגה וניקוי של הזיכרונות האלה", "Select all {n}":"בחירת כל ה-{}", "Nothing matches.":"אין תוצאות.", "The agent is the program that runs your tutor. Your files, memory and progress stay the same whichever one you use.":"הסוכן הוא התוכנה שמפעילה את המורה. הקבצים, הזיכרון וההתקדמות נשארים אותו דבר בכל סוכן.", "ready":"מוכן", "not ready":"לא מוכן", "not set up yet":"עוד לא הוגדר", "Type":"סוג", "Uses":"משתמש ב", "Used in":"שימש ב", "Status":"מצב", "Account":"חשבון", "Models":"מודלים",
    // exercises, brain panel, search and the rest
    "or":"או",
    "last":"אחרון",
    "last {}":"אחרון {}",
    "also":"גם",
    "from":"מתוך",
    "Next":"הבא",
    "lesson is in":"השיעור נמצא ב",
    "manage":"ניהול",
    "back":"חזרה",
    "shared":"משותף",
    "shared ideas":"רעיונות משותפים",
    "Remove from subject":"הסרה מהנושא",
    "not tied to any subject":"לא משויך לשום נושא",
    "fact":"עובדה",
    "concept":"מושג",
    "mistake":"טעות",
    "source":"מקור",
    "deadline":"מועד",
    "subject":"נושא",
    "web":"אתר",
    "file":"קובץ",
    "{n} solid":"{} יציבים",
    "{n} learning":"{} בלמידה",
    "{n} shaky":"{} לא יציבים",
    "model {}":"מודל {}",
    "effort {}":"מאמץ {}",
    "Practise {n} selected →":"תרגול {} שנבחרו ←",
    "Moved to {} · {n} memories came along":"הועבר אל {} · {} זיכרונות עברו איתו",
    "{n}/{n} problems":"{}/{} שאלות",
    "overdue":"באיחור",
    "{n}/{n} tests passed":"{}/{} בדיקות עברו",
    "{n}/{n} tests passed ✓":"{}/{} בדיקות עברו ✓",
    "--- output ---":"--- פלט ---",
    "final":"תשובה סופית",
    "ok":"תקין",
    "wrong":"לא נכון",
    "right":"נכון",
    "partial":"חלקי",
    "{n} correct":"{} נכונות",
    "{n} partial":"{} חלקיות",
    "{n} wrong":"{} שגויות",
    "answers: {n} correct":"תשובות: {} נכונות",
    "answers: {n} partial":"תשובות: {} חלקיות",
    "answers: {n} wrong":"תשובות: {} שגויות",
    "The password goes only from this app (on your computer) to Moodle, once, to get an app token. It's never saved; only the token is kept, in":"הסיסמה עוברת פעם אחת, רק מהאפליקציה הזו (במחשב שלך) אל Moodle, כדי לקבל קוד גישה. היא אף פעם לא נשמרת. נשמר רק הקוד, בקובץ",
    "In Moodle: your profile → Preferences →":"ב-Moodle: הפרופיל שלך ← העדפות ←",
    "Security keys":"מפתחות אבטחה",
    ", then copy the key for “Moodle mobile web service”. If it isn't listed, sign in once with the Moodle app on your phone.":", ואז מעתיקים את המפתח של „Moodle mobile web service”. אם הוא לא מופיע, מתחברים פעם אחת באפליקציית Moodle בטלפון.",
    "{n} files, {n} deadlines":"{} קבצים, {} מועדים",
    "Pick the Moodle courses to sync, and where each goes. Files go to the course's":"בוחרים אילו קורסים לסנכרן ולאן. הקבצים נכנסים לתיקיית",
    "folder and into memory; assignment and quiz deadlines appear under":"של הקורס ולזיכרון. מועדים של מטלות ובחנים מופיעים תחת",
    "Last sync {} · syncs again every 6 h":"סנכרון אחרון {} · מסתנכרן שוב כל 6 שעות",
    "Not synced yet · syncs again every 6 h":"עוד לא סונכרן · מסתנכרן כל 6 שעות",
    "Save & sync now":"שמירה וסנכרון עכשיו",
    "on your phone and press":"בטלפון ולוחצים על",
    "Start":"Start",
    "The one-time code pairs the bot with your chat; everyone else is ignored. Keep this app running (that's where the bot lives).":"הקוד החד-פעמי מחבר את הבוט לצ'אט שלך, וכל השאר לא מקבלים תשובה. צריך להשאיר את האפליקציה פועלת, כי הבוט רץ בתוכה.",
    "I pressed Start: check":"לחצתי על Start, אפשר לבדוק",
    "Start over":"להתחיל מחדש",
    "starts with the app":"מתחיל יחד עם האפליקציה",
    "Paired with":"מחובר אל",
    ": due flashcards with buttons":": כרטיסיות לחזרה, עם כפתורים",
    ": deadlines, homework, reviews":": מועדים, שיעורי בית וחזרות",
    "anything else: ask your tutor (same memory, “📱 Phone” session in History)":"כל דבר אחר: שאלה למורה (אותו זיכרון, שיחת „📱 Phone” בהיסטוריה)",
    "Daily nudge (only if something's due) at":"תזכורת יומית (רק אם יש מה לחזור) בשעה",
    "failed":"נכשל",
    "nearest":"הקרוב ביותר",
    "· below {} · above {}":"· מתחת {} · מעל {}",
    "tolerance":"סבילות",
    "copy":"העתקה",
    "insert {}":"הוספת {}",
    "in {}":"ב-{}",
    "Find":"למצוא",
    "LaTeX, e.g. \\frac{a}{b}":"LaTeX, למשל \\frac{a}{b}",
    "Work it out":"פתרון שלב אחר שלב",
    "Answer":"תשובה",
    "· your value:":"· הערך שלך:",
    "What if…?":"מה אם…?",
    "drag a given and watch the answer · click a name to put it on the x-axis":"גוררים נתון ורואים איך התשובה משתנה · לחיצה על שם שמה אותו בציר ה-x",
    "answer":"תשובה",
    "amber = right line, wrong indent":"כתום = שורה נכונה, הזחה שגויה",
    "purple = a decoy line":"סגול = שורת הסחה",
    "{n} line(s) missing":"חסרות {} שורות",
    "(prints nothing)":"(לא מדפיס כלום)",
    "{n} won't be needed":"{} מיותרים",
    "Drag blocks here, or click them":"גוררים בלוקים לכאן, או לוחצים עליהם",
    "What exactly does it print?":"מה בדיוק זה מדפיס?",
    "(an error counts: write e.g.":"(גם שגיאה נחשבת: כותבים למשל",
    "outdent":"הזחה החוצה",
    "indent":"הזחה פנימה",
    "up":"למעלה",
    "down":"למטה",
    "remove":"הסרה",
    "plan v{n}":"תוכנית גרסה {}",
    "foundation":"יסוד",
    "goal":"מטרה",
    "Work on this next":"לעבוד על זה עכשיו",
    "Why is this on the path?":"למה זה במסלול?",
    "it has the whole conversation so far":"כל השיחה עד עכשיו אצלו",
    "{n} due for review":"{} לחזרה",
    "last studied {}":"נלמד לאחרונה {}",
    "1 concept tracked":"מושג אחד במעקב",
    "Preparing search: {n} of 1 page":"מכין חיפוש: {} מתוך עמוד אחד",
    "Preparing search: {n} of {n} pages":"מכין חיפוש: {} מתוך {} עמודים",
    "{n} page searchable by words and by meaning, in any language":"עמוד אחד ניתן לחיפוש לפי מילים ומשמעות, בכל שפה",
    "{n} pages searchable by words and by meaning, in any language":"{} עמודים ניתנים לחיפוש לפי מילים ומשמעות, בכל שפה",
    "{n} page searchable by exact words":"עמוד אחד ניתן לחיפוש לפי מילים מדויקות",
    "{n} pages searchable by exact words":"{} עמודים ניתנים לחיפוש לפי מילים מדויקות",
    "{n} picture pages described":"{} עמודי תמונה תוארו",
    "Moved, with {}":"הועבר, יחד עם {}",
    "A to Z":"לפי א-ב",
    "Delete selected":"מחיקת הנבחרים",
    "1 link":"קשר אחד",
    "{n} links":"{} קשרים",
    "1 page":"עמוד אחד",
    "{n} pages":"{} עמודים",
    "Prompt":"הנחיה",
  };
  // messages that buttons send to the tutor for you: in your language, so the answer is too
  const SAY = {
    "Quiz me from memory on {} p.{}. One question at a time, and don't show me what it says before I try.":"תבחן אותי מהזיכרון על {} p.{}. שאלה אחת בכל פעם, ובלי להראות לי מה כתוב שם לפני שאנסה.",
    "Ask me a new question on the same idea as {}, which I got wrong. Let me try before you explain.":"תשאל אותי שאלה חדשה על אותו רעיון כמו {}, שבה טעיתי. תן לי לנסות לפני שתסביר.",
    "Build a syllabus for this subject using my goals and course materials.":"בנה סילבוס לנושא הזה לפי המטרות שלי וחומרי הקורס.", "Let's work on the unit \"{}\".":"בוא נעבוד על היחידה \"{}\".", "Let's go over the unit \"{}\" again.":"בוא נעבור שוב על היחידה \"{}\".",
    "I'd like to change the plan: ":"אני רוצה לשנות את התוכנית: ", "Let's continue my unfinished plan.":"בוא נמשיך את התוכנית שלא סיימתי.", "The plan looks good, let's start.":"התוכנית נראית טוב, בוא נתחיל.", "Let's work on \"{}\" next.":"בוא נעבוד עכשיו על \"{}\".",
    "I think I already know \"{}\". Check me with one quick question; if I'm right, mark it as known in the plan.":"נראה לי שאת \"{}\" כבר למדתי. תבדוק אותי בשאלה קצרה אחת, ואם אני צודק/ת, תסמן במפה שזה ידוע.", "Actually I'm not sure about \"{}\". Please teach it instead of skipping it.":"בעצם אין לי ביטחון ב-\"{}\". בבקשה ללמד את זה במקום לדלג.", "Why do I need \"{}\" for the goal? (Short answer, then carry on.)":"למה צריך את \"{}\" בשביל המטרה? (תשובה קצרה, ואז נמשיך.)",
    "I added these files to my materials: {}. Take a quick look and tell me in two lines what they cover.":"הוספתי את הקבצים האלה לחומרים שלי: {}. תסתכל עליהם בקצרה ותגיד לי בשתי שורות מה יש בהם.", "Why is this true? \"{}\" (memory node {})":"למה זה נכון? \"{}\" (memory node {})", "Last time I had this misconception: \"{}\". Check with one or two questions whether I still think that.":"בפעם הקודמת הייתה לי התפיסה השגויה הזו: \"{}\". תבדוק בשאלה או שתיים אם היא עדיין שם.",
    "Give me a quick 3-question recap quiz on the lesson \"{}\" (memory node {}).":"תן לי חידון חזרה קצר של 3 שאלות על השיעור \"{}\" (memory node {}).",
  };
  // content, not interface: never translated
  const SKIP = ".md,.msg.user,#title,.ht,.katex,code,pre,textarea,.sq,.quote,.mathpreview,#planGoal,#parkList,#learnedList,#courseBadge,.ce,.cr,#calcVars,#calcKeys,#glossList,math-field,#setupDlg,.nm,bdi,[data-own],.mode small,script,style";
  const KEY = "uh_lang", ATTRS = ["title", "placeholder", "aria-label"];
  const saved = localStorage.getItem(KEY) || localStorage.getItem("uh_setup_lang");
  let lang = saved || ((navigator.language || "").startsWith("he") ? "he" : "en");

  const squash = s => s.replace(/\s+/g, " ").trim();
  const compile = dict => Object.entries(dict).filter(([k]) => /\{n?\}/.test(k)).sort((a, b) => b[0].replace(/\{n?\}/g, "").length - a[0].replace(/\{n?\}/g, "").length)
    .map(([k, v]) => [new RegExp("^" + k.replace(/[.*+?^$()|[\]\\]/g, "\\$&").replace(/\{n\}/g, "([\\d.,]+)").replace(/\{\}/g, "(.+?)") + "$", "s"), v]);
  const pats = compile(HE), says = compile(SAY);
  const has = (d, k) => Object.prototype.hasOwnProperty.call(d, k);
  function match(list, s, inner){
    for (const [re, v] of list){ const m = re.exec(s); if (m){ let i = 0; return v.replace(/\{\}/g, () => inner(m[++i])); } }
    return null;
  }
  const part = s => /^\d/.test(s) ? look(s) || s : s;  // "3 files" inside a sentence; names stay as they are
  function look(s){
    if (has(HE, s)) return HE[s];
    const flip = x => x.replace(/[←→]/g, c => c === "←" ? "→" : "←");  // arrows point the other way in Hebrew
    const m = /^([^\p{L}\d{@≈]*)(.*?)([^\p{L}\d})'"”)]*)$/su.exec(s);  // symbols around the words: "↩ Back to lesson", "Deleted:"
    if (m && m[2]){
      if (m[1] && has(HE, m[2] + m[3])) return flip(m[1]) + HE[m[2] + m[3]];
      if (has(HE, m[2])) return flip(m[1]) + HE[m[2]] + flip(m[3]);
    }
    if (s.includes(" · ")){  // "3 files · 2 facts": piece by piece. A first piece that is a name (a session's title) stays
      const got = match(pats, s, part) || (m && m[1] && (x => x && flip(m[1]) + x)(match(pats, m[2] + m[3], part))); if (got) return got;
      const bits = s.split(" · "), out = bits.map((b, i) => (i || /^[\d·◆]/.test(b)) && look(b) || b);
      return out.some((b, i) => b !== bits[i]) ? out.join(" · ") : null;
    }
    return match(pats, s, part) || (m && m[1] && m[2] ? (x => x && flip(m[1]) + x)(match(pats, m[2] + m[3], part)) : null);
  }
  function t(s){
    if (lang !== "he" || !/[A-Za-z]/.test(s)) return s;
    const core = squash(s), he = core && look(core);
    return he ? s.match(/^\s*/)[0] + he + s.match(/\s*$/)[0] : s;
  }

  /* ---- the page: each translated text remembers its English, so the language can change at any moment ---- */
  const texts = new WeakMap(), attrs = new WeakMap();
  function doText(n){
    const el = n.parentElement; if (!el || el.closest(SKIP) || (el.closest("svg") && !n.data.startsWith("📍"))) return;
    const old = texts.get(n), en = old && old.he === n.data ? old.en : n.data, out = t(en);
    if (out !== en) texts.set(n, { en, he:out });
    if (out !== n.data) n.data = out;
  }
  function doAttrs(el){
    if (el.closest("#setupDlg") || el.dataset.ownTitle !== undefined) return;
    for (const a of ATTRS){
      const v = el.getAttribute(a); if (!v) continue;
      const all = attrs.get(el) || {}, en = all[a] && all[a].he === v ? all[a].en : v, out = t(en);
      if (out !== en){ all[a] = { en, he:out }; attrs.set(el, all); }
      if (out !== v) el.setAttribute(a, out);
    }
  }
  function walk(root){
    if (root.nodeType === 3) return doText(root);
    if (root.nodeType !== 1) return;
    doAttrs(root); root.querySelectorAll("[title],[placeholder],[aria-label]").forEach(doAttrs);
    if (root.closest(SKIP)) return;
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); while (w.nextNode()) doText(w.currentNode);
  }
  function page(){ document.documentElement.lang = lang; document.documentElement.dir = lang === "he" ? "rtl" : "ltr"; }
  function button(){ const b = document.getElementById("uiLang"); if (b){ b.textContent = lang === "he" ? "English" : "עברית"; b.lang = lang === "he" ? "en" : "he"; } }
  page();
  new MutationObserver(ms => {
    if (lang !== "he") return;
    for (const m of ms){ if (m.type === "childList") m.addedNodes.forEach(walk); else if (m.type === "characterData") doText(m.target); else doAttrs(m.target); }
  }).observe(document.documentElement, { childList:true, subtree:true, characterData:true, attributes:true, attributeFilter:ATTRS });
  function set(to){
    if (to === lang) return;
    lang = to; localStorage.setItem(KEY, to); page(); walk(document.body); button();
    window.dispatchEvent(new Event("uilang"));
  }
  document.addEventListener("DOMContentLoaded", () => { button(); const b = document.getElementById("uiLang"); if (b) b.onclick = () => set(lang === "he" ? "en" : "he"); });
  return { t, set, get lang(){ return lang; }, get he(){ return lang === "he"; },
    say: s => lang !== "he" ? s : has(SAY, s) ? SAY[s] : match(says, s, x => x) || s };
})();
