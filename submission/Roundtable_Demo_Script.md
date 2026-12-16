# Roundtable: what to say tonight (about 7 minutes)

Open the deck PDF and the site in **Safari**. Headphones on. Speak slowly. Say each bullet, then pause.

## Before you start
- Start the app: `cd /Users/aj.ts1758/FAEProject/FAEProject && .venv/bin/python app.py`
- Open http://127.0.0.1:5001 in Safari. Press **Aa Larger text**.
- Press **Play**, then **Stop**, so sound is allowed. If silent, press **No sound? Try another way**.
- Close every app that uses the microphone (it makes AirPods go mono).
- Share the Safari window. If he cannot hear the sound, use the ear bars.
- Do not open the Live call panel. We are not demonstrating it.

## Slide 1: Title (30 s)
- Good evening, sir. Our project is called **Roundtable**.
- On a video call, everyone's voice comes from the same place.
- We give every voice its own seat around you.
- I will mostly show it, not explain it.

## Slide 2: The problem (30 s)
- On a normal call, all voices come out of one spot.
- When people talk together, it is hard to follow one person.
- In a real room, your two ears tell you where each person sits.
- We rebuild that: each person gets a seat, and your ears do the rest.

## Slide 3: What we built (about 2 minutes)
- This is our studio, running on my laptop. The four people are voices around a table. I am in the middle.
- **Click Guided tour.** Let it run, about 85 seconds. Read each caption aloud as it appears.
- If he cannot hear well, point at the blue and orange bars.
- After it ends, say: you can also drag anyone closer, farther, or to the side, and turn your head.

### What the tour shows (read the captions)
- 1. Four people, one table: they talk at once, each in a different place.
- 2. A normal call: the same voices from one spot, hard to tell apart.
- 3. Around the table: each voice has a place. Watch the two ear bars.
- 4. Aarav walks across: the left bar falls and the right bar grows.
- 5. Kabir moves away: farther voices are quieter and sound more distant.
- 6. The room: echoes and reverb off, then on.
- 7. You turn your head: the room stays still, voices swing around you.
- 8. Focus: Meera is boosted and the others drop.
- 9. One voice circles you: front, sides, behind.

## Slide 4: Seeing the sound (1 minute)
- Spatial sound only works on headphones, so we made it visible too.
- Blue is your left ear. Orange is your right ear.
- When a voice moves right, the right bar and the needle move right.
- The caption says it in words, for example "front right, 1.5 metres".
- So you can follow it even without hearing the difference.
- **Do:** press Play, drag **Aarav** from left to right, point at the bars.
- **Do:** click **Normal call**, then **Around the table**, to compare.

## Slide 5: How a voice gets its seat (45 s)
- Four steps. Direction: the browser's head model sends each voice to the left or right ear, and front or back.
- Distance: farther voices are quieter and drier.
- Room: echoes and reverb put voices outside your head.
- Your head: when you turn, the room stays still and voices swing around you.
- Each one can be switched off, so you can hear what it adds.
- Honest point: it uses a generic head model, not one measured for each person.

## Slide 6: How we know it works (1 minute)
- We checked the engine with measurements, not only by ear.
- **Do:** open **Signal pipeline**, click **Run self-test**. Wait for 13 of 13 PASS.
- For example, a voice at 90 degrees is about 12 dB louder in the near ear.
- There are also 26 automated tests, and all pass.
- We built a listening test: three voices talk at once and a volunteer follows one.
- Honest point: we have **not** run it with volunteers yet, so we claim no result.
- Next steps: run it with classmates, and build live calls between people.

## Slide 7: Who did what (30 s)
- Manan built the original app and the first renderer. This stage he added webcam head tracking, the algorithm switches and the distance control.
- I built the live spatial engine and studio, the speech voices, the listening test and the guided tour.
- We reviewed each other's work and merged it into one branch on GitHub.
- Thank you. Questions? I can run the demo again.

## If something goes wrong
- No spatial effect heard (likely over a video call): stay calm. Say: "The bars show exactly what each ear receives." Read the captions aloud.
- No sound at all: press **No sound? Try another way**. If still silent, carry on with bars and captions.
- Page frozen: reload with Cmd+R.
- He asks about the Live call panel on the page: "That is the next stage, not part of today's demo."

## Do not say
- Do not say spatial audio **improves** understanding. We have no result yet.
- Do not claim live calls or measured latency.
- Do not mention his hearing. If it comes up: "Every sound also has a visual."

## Likely questions
- **Why headphones?** Each ear must get a different signal. Speakers blend them.
- **Is this a real HRTF?** No, the browser's generic one. Our "Tune for my ears" picks the best strength for each person.
- **What is next?** Run the listening test with volunteers, and live calls between people.
