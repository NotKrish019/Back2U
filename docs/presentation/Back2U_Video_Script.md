# Back2U: Multimodal Lost Property Re-Identification & Ownership Verification
## Video Presentation Script (Machine Learning Project)

**Target length:** 9 to 10 minutes
**Presenters:** **Krish** (11024210010) and **Anika Jain** (11024210031), who voice the recording side by side
**Deck:** `LiveProject Main PPT.pptx` (7 slides). The live demo runs between Slide 6 and Slide 7.

> **How to read this script**
> - **KRISH:** / **ANIKA:** who speaks the line. Speak it word for word or close to it.
> - **SCREEN:** what should be visible at that moment. **POINT AT:** the part of the slide to highlight with the cursor.
> - **ACTION:** what the person at the keyboard does during the demo.
> - Lines marked **HAND-OFF** are short transitions to the other speaker.

### Who Speaks What

The split follows the contributions on Slide 7: Krish covers the models, research and evaluation; Anika covers the problem, the system, and the application.

| Slide / part | Content | Speaker | Time |
|---|---|---|---|
| Slide 1 | Title & introduction | Krish (Anika says hello) | 0:35 |
| Slide 2 | Background and Domain | Anika | 0:45 |
| Slide 3 | Literature Review: research foundations (left) | Krish | 0:45 |
| Slide 3 | Literature Review: existing systems & research gap (right) | Anika | 0:30 |
| Slide 4 | Problem Identification | Anika | 0:50 |
| Slide 5 | Project Planning: Multimodal Retrieval Engine | Krish | 1:15 |
| Slide 5 | Project Planning: system layers, review, implementation plan | Anika | 0:35 |
| Slide 6 | References & Research Foundations + results | Krish | 1:05 |
| Demo 1 | Homepage | Anika | 0:20 |
| Demo 2 | Found report: college photo (Anika is the finder) | Anika | 0:40 |
| Demo 3 | Search: home photo (Krish is the owner) | Krish | 0:50 |
| Demo 4 | Claiming the laptop | Krish | 0:20 |
| Demo 5 | Staff dashboard & approval | Anika | 0:35 |
| Slide 7 | Limitations & future work | Anika | 0:20 |
| Slide 7 | Summary & thank you | Krish (both say thank you) | 0:20 |
| | **Krish total** | | **~4:55** |
| | **Anika total** | | **~4:55** |
| | **Total** | | **~9:50** |

**The demo story:** Anika plays the student who **finds** a laptop at college. Krish plays the **owner** who lost it and searches using a photo taken **at home**. Anika then switches to the **staff** role to verify and approve the claim.

---

## Before You Hit Record (Checklist)

1. **Services:** frontend at http://localhost:3000, backend at :8000, ML service at :8001. All three need to be running (Claude started them for this session).
2. **Warm up the models:** do one throwaway photo search so the first search on camera isn't slow.
3. **Photos ready** in an easy folder:
   - `laptop_college.jpg`: the laptop photographed **at college** (Anika's **Found** report)
   - `laptop_home.jpg`: the **same** laptop photographed **at home** (Krish's **search**)
4. **Three logged-in browser windows**, so nobody logs out on camera:
   - **Window A:** Anika's user account (the finder)
   - **Window B:** Krish's user account (the owner)
   - **Window C:** a staff/admin account (incognito)
5. **Dry run:** file the found report and search with the home photo to confirm the laptop ranks at or near the top. **Delete the test found report afterwards**, or the laptop will appear twice on camera. If the match is weak, retake the photos with the laptop filling most of the frame and a plain background.
6. **Open the PPT in slideshow mode**, then alt-tab to the browser for the demo and back to the slideshow for Slide 7.
7. Close notifications and personal tabs. Set browser zoom to 100% or 110%. Record at 1080p.

---

## SLIDE 1: Title [0:00 – 0:35]

**SCREEN:** Slide 1, "BACK2U: Multimodal Lost Property Re-Identification & Ownership Verification".

**KRISH:**
> "Hello everyone, and good [morning/afternoon]. I'm Krish..."

**ANIKA:**
> "...and I'm Anika Jain."

**KRISH:**
> "Today we're presenting our Machine Learning project, **Back2U**: *Multimodal Lost Property Re-Identification and Ownership Verification*.
>
> **POINT AT:** the Lost Item Query → AI Matching → Top Matches card stack.
> The idea is simple. You describe or photograph what you lost, our AI compares it against everything that's been found on campus, and you get a ranked list of top matches. It's built on four ideas you can see at the bottom: **image understanding, text co-retrieval, verified matches, and stronger communities.**
>
> We'll walk through the background, the research behind it, our system design, and then a live demo where we match a real lost laptop using just photos."

*HAND-OFF, KRISH:* "Anika, let's start with why this matters."

---

## SLIDE 2: Background and Domain [0:35 – 1:20]

**SCREEN:** Slide 2, "Background and Domain".

**ANIKA:**
> "Our domain is the **university lost and found**. University campuses are busy environments where personal belongings are frequently misplaced, and that makes recovery difficult.
>
> **POINT AT:** the four domain icons at the bottom left.
> Four things make this hard: a **large, diverse student population**, a **wide range of locations**, a **huge variety of personal belongings**, and the fact that recovery is **time-sensitive**.
>
> **POINT AT:** the three callouts on the photo.
> Students forget things in crowded spaces. Items may be found hours or days later, in a completely different location. And traditional systems rely on manual search and text descriptions, which are often vague or incomplete.
>
> **POINT AT:** Real-World Impact on the right.
> Solving this well means a **safer campus**, a **stronger community**, **less financial and emotional loss** for students, and real **support for university operations**."

*HAND-OFF, ANIKA:* "Krish, what does the research say?"

---

## SLIDE 3: Literature Review & Existing Systems [1:20 – 2:35]

**SCREEN:** Slide 3, "Literature Review & Existing Systems".

**KRISH:** *(left half: the four research cards)*
> "Our work builds on four research areas.
>
> **POINT AT:** Card 01.
> **One, object detection:** **Grounding DINO** finds objects from a text prompt, like 'laptop', instead of a fixed list of classes.
>
> **POINT AT:** Card 02.
> **Two, visual representation and metric learning:** **DINOv2** gives strong general-purpose visual features, and **supervised contrastive learning** teaches a model to pull photos of the *same* object together and push different objects apart.
>
> **POINT AT:** Card 03.
> **Three, multimodal retrieval:** **SigLIP 2** puts images and text into the same space, so a photo of a backpack and the words 'black backpack' or 'canvas bag' can be compared directly.
>
> **POINT AT:** Card 04.
> **Four, open-set recognition:** a model should be able to say 'unknown' instead of forcing every input into a class it already knows."

**ANIKA:** *(right half: existing systems and the gap)*
> "Compare that with how lost and found works today: **manual reporting**, **text-based search**, and **campus notice boards**.
>
> **POINT AT:** Key Limitations.
> They rely on exact keywords, have no visual similarity matching, are slow and manual, and can't tell whether two reports describe the **same physical item**.
>
> **POINT AT:** Research Gap.
> That's our research gap: existing systems don't use modern vision-language models, fine-grained instance retrieval, or open-set recognition, so there's a lot of room for a smarter and more reliable solution."

---

## SLIDE 4: Problem Identification [2:35 – 3:25]

**SCREEN:** Slide 4, "Problem Identification: Why Lost and Found Remains Unsolved".

**ANIKA:**
> "So why is lost and found still unsolved? We identified four core problems.
>
> **POINT AT:** the four cards on the left, one by one.
> **Vague and incomplete descriptions:** people write things like 'black backpack around library'. **High visual similarity across items:** there are dozens of nearly identical black backpacks on any campus. **Manual and inefficient processes.** And **limited use of multimodal information:** image, text, location and time are almost never used together.
>
> **POINT AT:** Real-World Challenges.
> In practice, items are easily misplaced in shared spaces, similar items are everywhere, an object looks different from different angles, and the location and time context is often missing.
>
> **POINT AT:** Limitations of Current Approaches.
> Keyword search, traditional image matching, standalone notice boards: none of them offers **ownership verification**.
>
> **POINT AT:** Key Problem banner.
> So our key problem is this: **current systems fail to combine visual, textual and contextual cues to match and verify the same physical item.**"

*HAND-OFF, ANIKA:* "Here's how we designed Back2U to solve that. Krish?"

---

## SLIDE 5: Project Planning / Proposal [3:25 – 5:15]

**SCREEN:** Slide 5, "Project Planning / Proposal: Proposed System Overview".

**KRISH:** *(User Query + Multimodal Retrieval Engine)*
> "This is our proposed system. **POINT AT:** User Query. A user queries with an **image**, **text**, or both, and it goes into our **Multimodal Retrieval Engine**.
>
> **POINT AT:** each stage of the engine, top to bottom.
>
> **First, object detection:** Grounding DINO can crop the item out of the background. In testing we found that using the full image was just as accurate and almost **20 times faster**, so the live system skips this step by default.
>
> **Second, the visual category gate.** It classifies every photo as **known, uncertain, or unknown** across our seven supported categories: laptops, phones, wallets, earphones, headphones, keys and books. Upload a coffee mug, and the system refuses instead of guessing.
>
> **Third, visual retrieval, our M4-C model:** a **DINOv2** backbone with a projection head we **trained with metric learning** on multi-view object data, alongside SigLIP 2 image embeddings. These turn each photo into a vector that identifies *this specific object*, not just 'a laptop'. We search those vectors with **FAISS**.
>
> **Fourth, semantic reranking with SigLIP 2:** if the user also typed a description, the text is compared with the found item's photo.
>
> **Fifth, verification and calibration:** a **logistic regression** model combines all these similarity signals into one calibrated probability that two photos show the same object."

**ANIKA:** *(Candidate Matches → User/Staff Review, system layers, plan)*
> "**POINT AT:** Candidate Matches.
> The output is a ranked list of candidate matches with confidence scores, like 0.92, 0.78 and 0.56 here.
>
> **POINT AT:** User / Staff Review.
> The AI never makes the final call. Users view the details, the owner verifies ownership with extra information, and staff confirm before the item is returned.
>
> **POINT AT:** the three layer bars.
> Underneath, there's a **Next.js frontend**, a **FastAPI backend**, and a SQL database layer, designed for PostgreSQL. The ML engine runs as its own separate service.
>
> **POINT AT:** Implementation Plan.
> We built it in four phases: dataset and model development, backend integration, frontend integration, and testing and deployment, with over 180 automated tests."

*HAND-OFF, ANIKA:* "Krish will explain the research behind each piece and how well it works."

---

## SLIDE 6: References & Research Foundations [5:15 – 6:20]

**SCREEN:** Slide 6, "References & Research Foundations".

**KRISH:**
> "Every part of Back2U is grounded in published research. **POINT AT:** the five references on the left. These are DINOv2, Objectron, Grounding DINO, Supervised Contrastive Learning, and SigLIP 2.
>
> **POINT AT:** Key Research Areas, left to right.
> **DINOv2** gives us a robust visual representation, which we keep frozen. **Supervised contrastive learning** drives our instance-separation training. **Grounding DINO** supports open-set perception. **SigLIP 2** provides the image-text semantics for text queries and reranking. And **Objectron**'s multi-view object data let us train and evaluate on the *same physical instance* seen from different angles.
>
> Now, how well does it work? On held-out Objectron objects, the correct item is the **top result 94% of the time** and in the **top five every time**. On **CO3D**, a dataset the model never saw during training, it's **75% top-1** and **86% top-5**.
>
> **POINT AT:** Logistic Calibration.
> The calibrated verifier reaches a **ROC-AUC of 0.98**. We only create an automatic match above **90% probability**, which gives **91% precision**, and a **false-match rate of just 0.6%** when the item isn't actually in the gallery. Our open-set gate rejected **70 of 71** unsupported objects.
>
> Enough slides. Let's see it live."

---

## LIVE DEMO [6:20 – 9:05]

> **Switch the screen from the slideshow to the browser.**

### Demo 1: Homepage [6:20 – 6:40]: ANIKA

**SCREEN:** http://localhost:3000
**ACTION:** Let the intro animation play, then scroll slowly through the homepage down to the **Research Foundations** section.

**ANIKA:**
> "This is the Back2U website. As you scroll, it tells the same story as our slides: every object has an identity, and the system has to find *this exact object*, not just its kind. You can even see our research foundations section down here. The two main actions are **'I lost something'** and **'I found something'**."

### Demo 2: Filing a FOUND report (college photo) [6:40 – 7:20]: ANIKA

**ACTION:** In **Window A** (Anika), click **"I found something"**. Upload **`laptop_college.jpg`** and fill in:
- **Item name:** Laptop
- **Description:** e.g. "Grey laptop with stickers on the lid, left on a bench"
- **Location:** e.g. "Library, 2nd floor" (use the real place)
- **When:** today, approximate time

**ACTION:** Submit. Show the **"Report submitted"** confirmation.

**ANIKA:**
> "Let's say I'm on campus and I **find a laptop** left on a bench. I take a photo right here at college, add a short description, where I found it, and when, and submit.
>
> In that moment the photo went through the engine from Slide 5. The category gate recognised it as a laptop, its embedding was computed, and it was added to the gallery of found items."

*HAND-OFF, ANIKA:* "Krish, I think this might be yours."

### Demo 3: Searching as the owner (home photo) [7:20 – 8:10]: KRISH

**ACTION:** Switch to **Window B** (Krish). Open **"I lost something"** / **Search**. In **"A · Photo"**, upload **`laptop_home.jpg`**. In **"B · Details"**, type e.g. "Grey laptop with stickers". Click **"Find my item"**.
**ACTION:** When results load, point at the **top candidate**, its **Similarity score**, and the **Strong / Possible match** tag. Click **"Compare"**.

**KRISH:**
> "Now I'm the **owner**. I lost my laptop, and the only photo I have of it is this one, taken **at home**. Different room, different lighting, different angle, different person.
>
> I upload it, add a short description, and search.
>
> And there it is: the laptop Anika found at college is the **top candidate**, with its confidence score. This is exactly the instance re-identification we talked about. The model matched the object itself, its shape, colour and stickers, not the background.
>
> Because the system has matched my lost report to this item, I can see the found photo **clearly** and the finder's **email**, so I can get in touch. Anyone who isn't matched sees a **blurred** photo and no contact details, so nobody can fake a claim by copying details from the picture or harvest finders' emails."

> **It will show "Possible match" with a low score (about 15%). Krish adds:**
> "It's marked *possible* because our automatic threshold is deliberately strict at 90%. It's still ranked first, and a human makes the final decision, which is exactly how we designed it."
>
> **Optional:** click **Compare** to show both photos side by side, unblurred, with the finder's email under "Found by".

### Demo 4: Claiming the laptop [8:10 – 8:30]: KRISH

**ACTION:** Click **"Open full report"** and submit a **claim** with proof, e.g. "There's a [describe sticker] on the lid, and my name is on the login screen".

**KRISH:**
> "It's mine, so I'll submit a **claim**, with proof that only the real owner would know. That's the **ownership verification** part of our title."

*HAND-OFF, KRISH:* "Over to staff. Anika?"

### Demo 5: Staff dashboard [8:30 – 9:05]: ANIKA

**ACTION:** Switch to **Window C** (staff). Open **/staff**. Show **Overview** (Open Reports, Pending Claims, Pending Matches), then open the claim showing **AI MATCH EVIDENCE** and **OWNERSHIP EVIDENCE**. Click **Approve**.

**ANIKA:**
> "This is the **User / Staff Review** box from Slide 5, made real. As staff, I see open reports, pending claims, AI-suggested matches, and a separate queue for uncertain matches.
>
> Here's Krish's claim, with the AI match evidence next to the ownership proof. It checks out, so I'll **approve** it. The item is marked returned, competing claims are closed, and it's removed from the search gallery. The laptop is **back to you**."

> **Optional, only if you're under time:** quickly show **Browse** (/browse) and the **Campus Hotspots map** (/map). Anika: "There's also a public browse page with privacy-safe previews, and a campus map showing where items are most often lost and found."

---

## SLIDE 7: Thank You [9:05 – 9:50]

> **Switch back to the slideshow, Slide 7.**

**ANIKA:**
> "**POINT AT:** Future Potential.
> We want to be honest about the limits. Our accuracy numbers come from research datasets, not real campus photos yet. We support seven item categories, and near-identical objects are still hard to tell apart, which is why a human always stays in the loop. Next, we plan to collect a real campus dataset of owner and finder photo pairs, add more categories, and fine-tune on that data."

**KRISH:**
> "**POINT AT:** Our Team.
> To sum up: Back2U combines open-set recognition, instance-level embeddings, vector search and calibrated verification, so a photo taken at home could find the same laptop photographed at college. I worked on the model development, research and evaluation..."

**ANIKA:**
> "...and I worked on the frontend, backend, database and testing."

**KRISH & ANIKA (together):**
> "Thank you for watching!"

**SCREEN:** Hold Slide 7 for 3 seconds, then stop the recording.

---

## Timing Adjustments

- **Over 10 minutes:** cut the Real-World Impact sentence on Slide 2, the "Limitations of Current Approaches" sentence on Slide 4, and the Implementation Plan sentence on Slide 5. That removes about 30 seconds and stays balanced.
- **Under 9 minutes:** add the optional Browse/Map tour, or have Krish search with a photo of a mug to show the gate refusing it ("We can't match this kind of item yet").

## Backup Plan

- **"The search didn't go through":** the ML service (port 8001) is down. Restart it and re-record that clip.
- **"Photo not recognised":** retake the photo with the laptop filling the frame and a plain background.
- **Laptop isn't the top result:** add distinctive details (stickers, colour, marks) in the description box to make it a multimodal query.
- **It's a recording:** record the demo in short clips and join them while editing. It doesn't need to be a single take.

## Converting to Word

- **Pandoc:** `pandoc Back2U_Video_Script.md -o Back2U_Video_Script.docx`
- **Or:** paste the text into Word or Google Docs (*File → Download → .docx*).
