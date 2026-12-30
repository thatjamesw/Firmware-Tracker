const ORIGINAL_SIGNALS = [
  "A quiet day is a good day to make something.",
  "The only thing flashing today is the coffee machine.",
  "Take something off standby. Maybe an idea.",
  "Good day to put your gear to work.",
  "The release notes can wait. Go make a little noise.",
  "Today’s greatest upgrade might be a walk.",
  "Every good project started as a tiny ‘what if?’",
  "Some days are for patches. Some days are for play.",
  "Give that half-finished project a second boot.",
  "Go make something worth a version two.",
  "The best discoveries rarely come with release notes.",
  "Brag a little. Even the smallest fix deserves a changelog.",
  "No restart required. A stretch is still a good idea.",
  "Go try the button you always wondered about.",
  "The first draft is allowed to look like a first draft.",
  "Your devices can sit this one out. Go get some daylight.",
  "Somewhere, a printer has decided that today is its day.",
  "Photograph the thing you walk past every morning.",
  "Five minutes of tinkering beats another hour of thinking about tinkering.",
  "A cable that works on the first try deserves a little ceremony.",
  "The light through your window has a different version every day.",
  "The best part of a side project is picking the next weird thing to try.",
  "Every time you label a cable, your future self gets a little gift.",
  "Try making the smallest version that still makes you smile.",
  "You can give one good idea an entire afternoon.",
  "The screwdriver you need is always in the drawer you checked first.",
  "Look for an interesting shadow. The rest of the photo can follow.",
  "Start with whatever’s already on your desk.",
  "The tiniest screw always has the biggest escape plan.",
  "There’s probably a shortcut on your favorite device that you’d actually use.",
  "Make the thing you’d be delighted to find in someone else’s workshop.",
  "A blank page is technically a very fast-loading interface.",
  "Use your favorite tool for something it was never marketed for.",
  "Tomorrow’s easy job might start with one small fix today.",
  "The spare cable has finally been vindicated.",
  "Go somewhere you can hear leaves moving.",
  "Try the version of the idea that takes ten minutes.",
  "Some days the whole victory is finding the right adapter.",
  "The old camera in the drawer still knows how to catch good light.",
  "A finished sketch can have wobbly lines.",
  "If you find the missing bit, check what it’s stuck to.",
  "Ask someone what they’ve been making lately.",
  "An empty afternoon is surprisingly good project material.",
  "The most optimistic word in any setup guide is ‘simply’.",
  "Take the longer route and see what’s changed.",
  "Build one small thing you can hand to somebody.",
  "A tidy workbench is its own kind of progress bar.",
  "Save a little attention for whatever catches your eye.",
  "Leave yourself a note about what finally worked.",
  "Somewhere in the house, a clock is still waiting for daylight saving to end.",
  "Put on a good record and do the easy part first.",
  "Give an old photo a second look. The interesting bit might be in the corner.",
  "A dedicated charging spot is a small luxury.",
  "Make something that only has to make sense to you.",
  "The little green light is doing a very good job of being green.",
  "Give yourself permission to follow the interesting question.",
  "One shelf, one drawer, one tiny win.",
  "The instruction manual probably has one genuinely good surprise in it.",
  "Go watch something that takes its own time.",
  "Let a happy accident have a second attempt.",
  "There’s a special satisfaction in putting the lid back on and having it fit.",
  "Your next favorite picture might already be on your camera.",
  "Give the idea a name you’ll remember tomorrow.",
  "The tape measure is somewhere measuring its own invisibility.",
  "Try changing just one thing and see what happens.",
  "A late start still leaves plenty of room for a good afternoon.",
  "An unlabelled switch is how every good workshop story begins.",
  "There’s a whole different view three steps to the left.",
  "Make a rough copy so the good materials can relax.",
  "A perfectly aligned label feels like a personal best.",
  "Spend a moment with the thing you fixed. It gets to keep working because of you.",
  "Take the photo before you tidy the table.",
  "The last ten percent of a battery has a flair for drama.",
  "A little curiosity travels well.",
  "A friend might be the exact right audience for your weird little prototype.",
  "The humble zip tie has saved more afternoons than it gets credit for.",
  "Go find a view that deserves a full minute.",
  "Today is a perfectly reasonable day to learn one small thing.",
  "There’s always one screw that wants a formal introduction.",
  "Revisit the place where you took a favorite photo.",
  "Keep the version that made you laugh.",
  "Every drawer of spare parts is a collection of very specific hopes.",
  "A few uninterrupted minutes can feel like a whole different day.",
  "Put the idea somewhere you can see it.",
  "A device that boots quietly has excellent manners.",
  "Try making a tiny improvement you’ll notice every morning.",
  "Sometimes the fun starts when the instructions run out.",
  "Today’s project can be as small as finding the right place for one thing.",
  "There is a hauntingly specific cable somewhere that fits exactly one thing.",
  "Go find out what the neighborhood sounds like with your headphones off.",
  "The first useful version is worth celebrating.",
  "Keep a photo of the messy middle. It tells a better story later.",
  "An old lens and new light make a good team.",
  "The box of spare screws is quietly training for its big moment.",
  "Pick up where you left off, even if it takes a minute to remember where that was.",
  "Some afternoons deserve a dedicated snack break.",
  "There’s a small thrill in hearing the problem disappear.",
  "Give your hands something interesting to do.",
  "A good question is a perfectly respectable project for the day.",
  "Look around for one thing that already works beautifully."
];

// Keep each set of openings and endings compatible in every combination.
function variations(openings, endings) {
  return openings.flatMap(opening => endings.map(ending => opening + " " + ending));
}

const SIGNAL_SETS = [
  ORIGINAL_SIGNALS,
  variations([
    "The spare USB cable", "The card reader", "The lens cap", "The little hex key",
    "The charging cable", "The SD card adapter", "The spare battery", "The good pencil",
    "The tape measure", "The small screwdriver"
  ], [
    "usually turns up in the first place you looked.", "might still be in yesterday’s bag.",
    "is easier to find with a bit of bright tape on it.", "will turn up when the replacement ships.",
    "was right here a minute ago.", "probably deserves a spot of its own.",
    "is often closer than you think.", "might be under that pile of papers.",
    "has a regular spot in the top drawer. In theory.", "is worth keeping within reach."
  ]),
  variations([
    "Try a photo of your street", "Take a picture of the view from your window", "Photograph a staircase",
    "Take a photo of a tree", "Photograph a familiar corner", "Take a picture of your workbench",
    "Photograph a favourite spot", "Take a photo of a building you like", "Photograph a doorway", "Try a landscape"
  ], [
    "in the early morning.", "from a lower angle.", "in soft light.",
    "with a little more space around the subject.", "in black and white.", "from a different angle.",
    "with the camera you have handy.", "in the last light of the day.", "on a cloudy day.",
    "and try a tighter crop."
  ]),
  variations([
    "Grind a touch finer.", "Grind a touch coarser.", "Try a little less water.",
    "Try a little more water.", "Brew a few degrees cooler.", "Use a gram less coffee.",
    "Use a gram more coffee.", "Try a slightly longer brew.", "Try a slightly shorter brew.",
    "Brew the same beans with different water."
  ], [
    "Does the sweetness change?", "Taste it again as it cools.", "Would you do it again?",
    "See how long the finish lasts.", "Keep everything else the same.", "What happens to the texture?",
    "Compare it with yesterday’s cup.", "Do you prefer it this way?", "Is the difference noticeable?",
    "If you like it, jot down the recipe."
  ]),
  variations([
    "The grinder is quiet again.", "The coffee’s had a minute to cool.", "The coffee’s ready.",
    "The first cup is poured.", "The last drop just went through the filter.",
    "The kitchen smells of fresh coffee.", "There’s enough coffee for two.",
    "The mugs are full.", "The coffee’s just the right temperature.", "There’s a fresh pot on."
  ], [
    "The inbox can wait.", "Time for a few minutes away from the screen.",
    "That’s a good start.", "Enjoy the first sip.", "No need to rush this bit.",
    "The best seat might be by the window.", "The release notes will still be there later.",
    "A quiet moment well earned.", "Good time to put a record on.", "How’s the coffee today?"
  ]),
  variations([
    "A faster startup", "A quieter fan", "A clearer menu", "A more reliable connection",
    "A shorter charging time", "A better battery indicator", "A quicker search",
    "A smoother scroll", "A more responsive shutter", "A simpler setup"
  ], [
    "is the kind of update you notice.", "might only get one line in the release notes.",
    "makes a good device a little better.", "is a small change that adds up.",
    "is worth a restart.", "would be a welcome surprise.",
    "rarely makes the headlines.", "is easy to take for granted.",
    "can make an old device feel new again.", "would make a nice change from ‘minor bug fixes’."
  ]),
  variations([
    "A few minutes with a camera", "A walk around the block", "A break from the screen",
    "A little time in the workshop", "A look through old photos", "A quiet cup of tea",
    "A change of scenery", "A chat with a friend", "A bit of fresh air", "A favourite album"
  ], [
    "might be just what you need.", "can help when you’re stuck.",
    "sounds like a good way to spend a break.", "can put a problem in perspective.",
    "might give you a new idea.", "makes a nice change from checking for updates.",
    "can turn a slow afternoon around.", "is worth making time for.",
    "can help you come back with fresh eyes.", "might be a good way to end the day."
  ])
];

// Deal one from each set per round. A stride coprime to 100 visits every
// pairing before repeating and varies both halves of a prompt each round.
const DAILY_SIGNALS = ORIGINAL_SIGNALS.flatMap((_, round) =>
  SIGNAL_SETS.map((set, i) => set[(round * 37 + i * 13) % set.length])
);

function dailySignalIndex(date = new Date()) {
  // Convert the local calendar date to a day index so DST can't shift the rotation.
  const day = Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / 86_400_000;
  return (day % DAILY_SIGNALS.length + DAILY_SIGNALS.length) % DAILY_SIGNALS.length;
}

function tuneSignal(shuffle = false) {
  const today = dailySignalIndex();
  const signal = document.getElementById("daily-signal");
  let index = today;
  if (shuffle) {
    const current = Number(signal.dataset.index);
    // Change both the theme and the landscape on each retune.
    const channels = DAILY_SIGNALS.map((_, i) => i).filter(i =>
      i !== today && i % 4 !== current % 4 && i % SIGNAL_SETS.length !== current % SIGNAL_SETS.length
    );
    index = channels[Math.floor(Math.random() * channels.length)];
  }
  signal.dataset.index = index;
  signal.dataset.palette = index % 4;
  document.getElementById("signal-channel").textContent = `CH ${String(index + 1).padStart(3, "0")}`;
  const quote = document.getElementById("daily-signal-quote");
  quote.textContent = `“${DAILY_SIGNALS[index]}”`;
  document.getElementById("reset-signal").hidden = index === today;
  if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    signal.querySelectorAll(".signal-wave").forEach((wave, i) => {
      wave.animate([
        {opacity: 0, transform: "scale(.5)"},
        {opacity: 1, transform: "scale(1.15)"},
        {opacity: 1, transform: "scale(1)"}
      ], {duration: 950, delay: i * 120, fill: "backwards"});
    });
    quote.animate([{opacity: 0, transform: "translateY(8px)"}, {opacity: 1, transform: "none"}], 300);
  }
}

function initSignalControls() {
  const tune = document.getElementById("tune-signal");
  tune.addEventListener("click", () => tuneSignal(true));
  document.getElementById("reset-signal").addEventListener("click", () => {
    tuneSignal();
    tune.focus();
  });
}

export {DAILY_SIGNALS, SIGNAL_SETS, dailySignalIndex, initSignalControls, tuneSignal};
