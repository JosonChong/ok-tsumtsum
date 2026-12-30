// The better way of playing: reads the board and plans the chains in board.py instead of in the
// upstream script, and shares screenshots. Loaded after the upstream script; `betterPlay` in the
// settings turns it on.
var playBetter;
(function () {
  var upstreamStart = start, upstreamPaths = calculatePaths;
  var upstreamRound = Tsum.prototype.taskPlayGameQuick, upstreamScan = Tsum.prototype.scanBoardQuick;
  var unlock = false;
  var on = false;
  var tsum = null, own = '', forced = '', looking = false;  // the script of the own Tsum, and the Skill Type setting
  var LONG = 7;  // like board.py
  var fresh = false, resumed = false;  // nothing done yet; playing a round that was already running
  var atHome = false;  // started from the home page, in a game that has been running for a while
  var ENDS = 4;  // seconds left when the last bubbles are popped
  var RESULTS = 30000;  // ms after a round in which unknown screens are its bonus and results, 9 to 24 s
  var ITEM = 250;  // ms after a tap on an item, it takes less until it looks chosen
  var SETTLE = 200;  // ms after linking, for Tsums to start falling
  var MASHED = 4000;  // ms after a tap on the skill button; the animation is bright first, then dark
  var LOOK = 130;  // ms between two looks that are compared: pictures come faster than Tsums move

  // For missions, one after the other: save up one kind of Tsum until a chain of `least` is possible, and link up to
  // `most` of them, `times` times (0: all round). hold: ms without the skill and bubbles, they would clear what is saved. They
  // are used right after the chain, or when none was possible for that long. want: how many it has to be in the end, some
  // are only seen while the chain is held. Shortly before the end the longest one is linked, whatever it is.
  // Or {short: 4}: no longer chains than this, but more of them.
  // Or {fever: true}: as many fevers as possible. The bar only fills between two of them, so near the end of one the
  // skill is kept, and all bubbles of a fever, to fill it at once.
  // Or {exact: 350, every: 0}: links until the counter shows exactly that many coins, then waits for the end of the
  // round. every: 10 or 100: only the last digits have to be right.
  var aims = [], linkedFor = 0, current = {}, freed = 0;
  var full = false, changed = false;  // the skill of a Tsum with `change`: ready, when it was used
  var PICKY = 5000;  // ms after it to look for a chain that is longer than needed
  var FREE = 1500;  // ms for the skill and the bubbles, then the next ones are saved
  var REPAIRS = 4, PART = 8, DEAD_END = 6, UNDO = 60;  // seconds that are needed for a way out of one, ms per link
  var FADING = 0.4;  // of a fever, 5 of its 13 seconds
  function saving() {
    if (current.fever && __secondsLeft() > LAST_SECONDS) {
      var left = __fever();
      return left >= 0 && left < FADING;
    }
    if (!current.hold) return false;
    if (Date.now() - freed > current.hold) freed = Date.now();
    return Date.now() - freed > FREE;
  }
  var LAST_SECONDS = 5;  // then it's too late to save any more
  var SPARE = 2, SPARE_UNTIL = 16;
  // More than needed makes up for links that fail, but a board rarely holds much more than 32 of a kind, and an
  // early start leaves time to find a way out of a dead end.
  function spare() {
    var left = __secondsLeft();
    return left > 35 ? SPARE : left > 26 ? 1 : 0;
  }
  var SOME = 5, CHANGE_UNTIL = 22;  // own ones that may still be missing when nothing else can be cleared; seconds left
  var LAST_CHAIN = 8, LAST_LEAST = 12;  // a long chain takes 2 to 3 seconds
  // The way of these Tsums to a long chain: first fill the skill, then save the own ones, use it, link them.
  function exactly() { return current.exact && !current.every; }
  function changing() { return !!(current.collect || current.mine); }
  function aim() {
    var goal = nextAim();
    if (goal.want && tsum && tsum.change) {
      if (full || changed) {  // not much more than needed ever fits on the board
        if (!goal.last) goal = {least: goal.want + (__secondsLeft() > SPARE_UNTIL && !(changed && Date.now() - changed > PICKY) ? 1 : 0), want: goal.want, most: goal.want + SPARE + 2, hold: goal.hold};
        goal.mine = true;
      } else if (!goal.last) return {collect: true};
    }
    return goal;
  }
  function nextAim() {
    if (aims.length && aims[0].times && linkedFor >= aims[0].times) {
      aims.shift();
      linkedFor = 0;
    }
    var goal = aims[0], left = __secondsLeft();
    if (!goal) return {};
    if (goal.want && tsum && tsum.ice) return {ice: goal.want, short: LONG - 1};  // her skill makes the chain; no bubbles
    if (goal.want && left <= LAST_CHAIN) {
      return goal.over ? {} : {least: LAST_LEAST, want: goal.want, most: goal.most, hold: goal.hold, last: goal};
    }
    // There is only time for one of them, so rather some more than needed while there is time.
    if (goal.want && left > SPARE_UNTIL) {
      return {least: goal.want + spare(), want: goal.want, most: goal.want + SPARE + 2, hold: goal.hold};
    }
    return goal.exact || left > LAST_SECONDS ? goal : {};
  }

  playBetter = function (value) { on = !!value; };
  playBetter.aim = function (list) {
    aims = list.slice();
    linkedFor = 0;
    current = {};
    full = changed = false;
    freed = Date.now();
  };

  playBetter.goal = function () { return current = aim(); };
  playBetter.saving = saving;
  playBetter.ice = function () { return current.ice || 0; };
  playBetter.linked = function () { linkedFor++; };

  // How to move from one Tsum to the next: ms, and in how many steps. If the finger just jumps, the
  // game can miss a Tsum, and one gap ends the chain.
  playBetter.finger = function () { return {time: 20, steps: 4}; };

  start = function (settings) {
    playBetter(settings.betterPlay);
    unlock = !!settings.unlockWhenSeen;
    fresh = !!settings.autoPlayGame;
    atHome = !!settings.atHome;
    if (atHome) startAtOnce();
    playBetter.aim(settings.aims || []);
    own = settings.skillType;
    forced = settings.playStyle || (settings.overrideSkillType ? 'any' : '');
    var name = forced || __lastTsum();
    settings.skillType = useTsum(name);
    settings.skillLevel = __skillLevel(name) || settings.skillLevel;
    return upstreamStart(settings);
  };

  // The original waits some 4 seconds before it looks at anything, and longer on each page until the first round.
  function startAtOnce() {
    var wait = sleep, waitFor = Tsum.prototype.sleep, begin = TaskController.prototype.start;
    sleep = Tsum.prototype.sleep = function () {};
    TaskController.prototype.start = function () {
      sleep = wait;
      Tsum.prototype.sleep = waitFor;
      TaskController.prototype.start = begin;
      ts.isStartupPhase = false;
      this.interval = 50;
      return begin.call(this);
    };
  }

  // Linking and bubbles are the same for all Tsums. What is special about one is in its own script, see
  // the folder tsums. All parts are optional and get the Tsum object of the upstream script as `this`:
  //   skillType         how the upstream script calls the skill
  //   roundStart()
  //   look(board)       after each look at the board. true: played itself, look again
  //   skill(board)      the skill is ready. true: used
  //   keep(bubbles)     how many bubbles not to pop now
  //   onlyLong          during red light only long chains count
  //   mash              tap the skill button after each chain: the skill starts the moment it's full, and
  //                     what is cleared after that counts for the next one. skill() gets that time then
  //                     (a function can tell when, and return another place to tap)
  //   ownFirst          link the own Tsum before all others, so that the skill is ready sooner
  //   head()            its head on the skill button, if it isn't in the middle: left, top, size
  //   glow              during the skill different Tsums can be linked together: the outline is 'green' or 'gold',
  //                     or his name if both kinds are in the picture ..._friends.png
  //   ice               the skill freezes Tsums: they aren't linked, board.ice tells where the most are
  //   change            how many others the skill turns into own ones, at least
  //   any()             during the skill all Tsums can be linked with each other: how many at a time, 0: not now
  //   reach()           how far apart it can be linked now, 0: as usual
  playBetter.tsums = {};
  playBetter.BURST = {  // any Tsum whose skill only has to be started
    mash: function () { return !(this.noSkillLastFeverSec > 0); },
    ownFirst: true
  };
  function value(game, option) { return typeof option === 'function' ? option.call(game) : option; }
  playBetter.LOOK = LOOK;
  playBetter.CHANGES = 1500;  // how long the animation takes when others are turned into own ones
  playBetter.SETTLE = 100;  // after linking; no pause at all or 200 ms clears no more
  playBetter.BARREN = 6;  // looks without a chain until the Tsums are mixed
  playBetter.BARREN_SAVING = 2;  // the same while Tsums are saved up: nothing else comes from waiting
  // The fan hardly moves the lowest ones. Tilting the phone does.
  playBetter.MIX = 500;
  playBetter.mix = function (turn) {
    if (turn % 2 && __tilt(turn % 4 === 1 ? 'left' : 'right')) {
      this.sleep(playBetter.MIX);
      __tilt('down');
      return;
    }
    this.tap(Button.gameRand, 60);
    this.tap(Button.gameRand, 60);
  };
  playBetter.LONG = LONG;
  playBetter.awayFrom = awayFrom;
  playBetter.place = place;

  // Play with the script of this Tsum, if there is one. Returns the Skill Type.
  function useTsum(name) {
    var script = playBetter.tsums[name];
    tsum = on && script || null;  // the original way only takes the Skill Type
    if (script && (on || script.skillType !== 'no_skill')) return script.skillType;
    var skill = __skillType(name) || own;
    if (on && !script && skill === 'burst') tsum = playBetter.BURST;
    return skill;
  }
  playBetter.use = useTsum;

  function wearing(game, name) {
    game.skillType = useTsum(name);
    game.skillLevel = __skillLevel(name) || game.skillLevel;
  }

  // Some scripts depend on the skill level: once after the start, it is read from the page of the Tsums.
  function readLevel(name) {
    if (!__readLevel(name)) return false;
    this.tap({x: 900, y: 1650});
    this.sleep(1500);
    if (this.findPage(2, 3000) === 'TsumsPage') {
      this.sleep(500);
      __readLevel(name);
      this.tap(Page.TsumsPage.back);
      this.sleep(1500);
    }
    return true;
  }

  // On the way to a round the home page shows the own Tsum.
  var upstreamFind = Tsum.prototype.findPageObject;
  // Pages that only have to be closed. Still there after a while: an event moved their button, or it only looks
  // like that page. Then it counts as unknown.
  var CLOSES = ['TodayMissions', 'TodayMission', 'ScorePage', 'ProfilePage', 'SquarePage', 'FriendInfo', 'LevelUp',
                'HighScore', 'ClosePage', 'ReceiveSkillTicket', 'ReceivePremiumTicket', 'ExtraUpdate', 'MagicalTime'];
  var shown = '', since = 0;
  function stays(name) {
    if (name !== shown) {
      shown = name;
      since = Date.now();
    }
    return CLOSES.indexOf(name) >= 0 && Date.now() - since > 20000;
  }

  Tsum.prototype.findPageObject = function (times, timeout) {
    var page = upstreamFind.call(this, times, timeout);
    if (page && stays(page.name)) page = null;
    __page(page ? page.name : '');
    if (looking && page && (page.name === 'FriendPage' || atHome && page.name === 'ProfilePage')) {
      var name = __whichTsum(own);
      if (name) {
        looking = false;
        wearing(this, name);
        if (on && tsum && readLevel.call(this, name)) wearing(this, name);
      }
    }
    return page;
  };

  var upstreamItems = Tsum.prototype.checkGameItem;
  Tsum.prototype.checkGameItem = function () {
    var wait = this.sleep;
    if (on) this.sleep = function () { wait.call(this, ITEM); };
    try {
      upstreamItems.call(this);
    } finally {
      this.sleep = wait;
    }
    __itemsChosen();
  };

  // Events bring pages nobody knows yet. The original taps the same places forever, this looks for a button.
  Tsum.prototype.exitUnknownPage = function () {
    var place = __wayOut();
    if (place) this.tap(JSON.parse(place));
    else keycode('KEYCODE_BACK', 50);
    this.sleep(500);
  };

  // From one round to the next as fast as the game allows. The original sleeps for as long as the slowest phone needs.
  var upstreamGo = Tsum.prototype.goGamePlayingPage;
  Tsum.prototype.goGamePlayingPage = function () {
    if (!on || this.isStartupPhase) return upstreamGo.call(this);
    var lost = 0, started = 0;  // looks at unknown screens in a row; when the round was started
    var last = '', times = 0;  // the same page again and again: its button doesn't work
    var counting = this.roundOver ? this.roundOver + RESULTS : 0;  // until then unknown screens are the results
    this.roundOver = 0;
    while (this.isRunning) {
      if (lost % 8 === 0 && !this.isAppOn()) this.startApp();
      var found = this.findPageObject(1, 0), page = found ? found.name : 'unknown';
      log(this.logs.currentPage, page, 'play');
      if (page === 'unknown') {
        lost++;
        if (Date.now() - started < 8000) {  // loading
          this.sleep(200);
        } else if (Date.now() < counting) {
          // No back key here: the game asks whether to quit, and the results wait behind that question.
          var button = lost % 4 === 0 && __exitButton();
          if (button) this.tap(JSON.parse(button));
          else this.skipResults();
          this.sleep(250);
        } else if (lost > 12 || lost % 4 === 0) {
          this.exitUnknownPage();
        } else {
          this.skipResults();
          this.sleep(400);
        }
        continue;
      }
      lost = 0;
      times = page === last ? times + 1 : 0;
      last = page;
      if (times > 5 && page !== 'GamePlaying') {
        this.exitUnknownPage();
      } else if (page === 'GamePlaying') {
        if (this.findPage(1, 500) === 'GamePlaying') return;
      } else if (page === 'FriendPage') {
        this.lastVisitedPages.gameFriend = true;
        this.tap(found.next);
        this.leave(page, 3000);
      } else if (page === 'ProfilePage' && atHome && looking && times < 4) {
        this.sleep(200);  // its button isn't still yet: which Tsum is it?
      } else if (page === 'ProfilePage' && (atHome || Date.now() < counting)) {
        // The home tab, which comes after the results. It has the same play button as the ranking.
        this.tap(Page.FriendPage.next);
        this.leave(page, 1200);  // the button can be there before it works: then again
      } else if (page === 'StartPage') {
        this.sleep(300);
        this.checkGameItem();
        this.sendMoneyInfo();
        this.lastVisitedPages.gameStart = true;
        this.tap(Button.outStart);
        this.leave(page, 5000);
        started = Date.now();
      } else if (page === 'GamePause') {
        this.tap(found.next);
        this.sleep(500);
      } else {
        this.tap(found.back);
        if (page === 'ClosePage') this.tap({x: 310, y: 1588 - 140});
        this.sleep(700);
      }
    }
  };

  // The results of a round: a tap shows them at once, the next one closes them.
  Tsum.prototype.skipResults = function () {
    this.tap(Button.gameQuestionCancel);
    this.tap(Button.gameQuestionCancel2);
    this.tap(Button.outClose);
  };

  // Waits until this page is gone, not longer than ms.
  Tsum.prototype.leave = function (page, ms) {
    var end = Date.now() + ms;
    while (this.isRunning && Date.now() < end && this.findPage(1, 0) === page) this.sleep(100);
  };

  // 3 seconds between two rounds in the original; hearts and the like still come first when it's their time.
  var upstreamTask = TaskController.prototype.newTask;
  TaskController.prototype.newTask = function (name, run, interval) {
    var args = Array.prototype.slice.call(arguments);
    if (on && name === 'taskPlayGameQuick') args[2] = 300;
    args[1] = function () {
      if (name !== 'requestTsumMonitor') finishRound();
      return run.apply(this, arguments);
    };
    return upstreamTask.apply(this, args);
  };

  // Started in the middle of a round: that one is played first. Hearts, rewards and the like begin on the home page,
  // and on their way there they would give it up.
  function finishRound() {
    if (!fresh) return;
    fresh = false;
    var page = ts.findPage(1, 2000);
    if (page === 'ClosePage') {  // the pause menu can look like that; closing it goes on with the round
      ts.tap(Page.ClosePage.back);
      ts.sleep(1000);
      page = ts.findPage(1, 2000);
    }
    if (page !== 'GamePlaying' && page !== 'GamePause') return;
    log('A round is running, playing it to its end');
    resumed = true;
    try {
      ts.taskPlayGameQuick();
    } finally {
      resumed = false;
    }
  }

  Tsum.prototype.taskPlayGameQuick = function () {
    if (!on) {
      if (resumed) this.goGamePlayingPage();
      if (resumed && !forced) wearing(this, __tsumInRound());
      looking = !forced;
      return upstreamRound.call(this);
    }
    this.isPause = false;  // reading the board takes 20 ms, not worth pausing the game for
    this.requestTsumMonitor();
    if (unlock && __lockSeen()) this.taskAutoUnlockLevel();
    log(this.logs.gameStart);
    looking = !forced;
    this.retries = 0;
    try {
      do {
        this.goGamePlayingPage();
        looking = false;
        if (resumed && !forced) wearing(this, __tsumInRound());
        log(this.logs.fastGaming);
        __newRound(this.tsumCount);
        freed = Date.now() - FREE;
        if (resumed) __dontCount();  // only a part of it, and nobody knows what its items cost
        __tilt('down');  // with the gyro option of the game on, Tsums would float without this
        if (tsum && tsum.roundStart) tsum.roundStart.call(this);
      } while (this.playRound() === 'again');
    } finally {
      __endRound();
    }
  };

  // More coins than the mission wants: that round can't be won any more. The pause menu starts the next one at once.
  // After some of them it goes to the home page, for another Tsum. Returns if it's left, and what comes next.
  Tsum.prototype.leaveRound = function () {
    var again = this.retries < RETRIES;
    this.tap(Button.gamePause);
    for (var look = 0, page; look < 10; look++, this.sleep(200)) {
      page = this.findPage(1, 0);
      if (page === 'GamePause' || page === 'ClosePage') break;  // the menu can look like that
    }
    if (look === 10) return false;  // the time was up, or a skill is in the way
    log((this.exact && this.exact.blocked ? 'No coins any more, ' : 'Too many coins, ') + (again ? 'starting the round again' : 'leaving the round'));
    __dontCount();
    this.tap(again ? RESTART : GO_HOME);
    this.leave(page, 3000);
    this.retries++;
    return again ? 'again' : 'over';
  };

  // Upstream's round takes three screenshots per look at the board. Here one does for everything.
  Tsum.prototype.playRound = function () {
    var burst = this.skillType === 'burst' || this.skillType === 'burst_bubbles';
    var barren = 0, mixed = 0, dark = 0, upright = Date.now();
    this.red = null;
    this.exact = null;
    for (this.runTimes = 0; this.isRunning; this.runTimes++) {
      var img = this.screenshot(), playing = isPlaying(this, img);
      // With a certain number of coins to reach it matters for every Tsum, also if its script starts the skill itself.
      var ready = playing && (current.exact || this.skillType !== 'no_skill')
        && this.checkSkillReadiness(img, Button.gameSkill1) === 'active';
      releaseImage(img);
      if (!playing) {
        if (this.isOver()) {
          log(this.logs.gameOver);
          this.roundOver = Date.now();
          return;
        }
        continue;
      }
      this.lastVisitedPages[ready ? 'gameSkillActive' : 'gameSkillInactive'] = true;
      if (Date.now() - upright > 1000) {  // BlueStacks lets go when another window is clicked, and all Tsums float up
        __tilt('down');
        upright = Date.now();
      }

      var board = this.scanBoardQuick();
      if (board.dark && this.mashed && Date.now() - this.mashed < MASHED && tsum && tsum.skill) {
        // One of the taps between the chains has started the skill.
        var started = this.mashed;
        this.mashed = 0;
        log(this.logs.useSkill);
        tsum.skill.call(this, board, started);
        continue;
      }
      if (board.dark) {  // frozen by a skill animation, links would be lost
        dark = dark || Date.now();
        if (Date.now() - dark > ASKS) this.answerSkill();
        this.sleep(SETTLE);
        continue;
      }
      dark = 0;
      if (current.exact && this.playExactly(board, ready)) {
        var left = this.exact && this.exact.lost && this.leaveRound();
        if (left) return left;
        continue;
      }
      if (changing()) {
        if (this.changeOthers(board, ready, barren)) continue;
        ready = false;
      }
      var kept = saving() || current.least && board.chains.length && (board.chains[0].saved || board.chains[0].length >= current.least);
      if (!kept && tsum && tsum.look && tsum.look.call(this, board)) continue;
      if (kept) {
        ready = false;  // the skill would clear what is saved
      } else if (ready && burst && !(this.noSkillLastFeverSec > 0)) {
        this.tap(Button.gameSkill1, 10);
        this.mashed = Date.now();
      } else if (ready && this.useSkill(board)) {
        continue;  // the board has changed
      }

      var paths = this.withoutFailed(calculatePaths(board, this.logs), board);
      this.linkChains(paths, board);
      barren = paths.length ? 0 : barren + 1;
      var nearly = current.mine && changed && board.filter(function (t) { return t.tsumIdx === board.mine; }).length >= current.want;
      if (current.hold && saving() && barren >= (nearly ? playBetter.BARREN : playBetter.BARREN_SAVING)) {
        barren = 0;
        playBetter.mix.call(this, mixed++);
      } else if (!ready && !nearly && (barren >= (saving() ? playBetter.BARREN_SAVING : playBetter.BARREN) || (this.useFan && this.runTimes % 4 === 3))) {
        this.tap(Button.gameRand, 60);
        this.tap(Button.gameRand, 60);
        barren = 0;
      }
      this.sleep(playBetter.SETTLE);
    }
  };

  // How many coins a chain of 3, 4, ... gives, says disneytsumtsum.fandom.com/wiki/Coins. Fewer if the game misses a link.
  var GAINS = {3: 0, 4: 1, 5: 3, 6: 5, 7: 7, 8: 10, 9: 13, 10: 16};
  var BLOCKED = 12000;  // ms without any coins, when the own Tsums can't be linked as the skill would get full
  var COUNTED = 900, SURELY = 2500;  // ms until the counter shows them, mostly and always
  var NOTHING = 7000;  // ms until a skill surely gives no coins: some first show a film, and the last chain gives a few
  var FEW_COINS = 10, USABLE = 8;  // seconds in which a full skill can still be used
  var ARRIVE = 2500;  // ms until the button shows how much the linked own ones fill it
  var SHORT = 6;  // the longest chain without a bubble
  var NEAR = 60;  // coins that are missing when it gets careful
  var ONE_BUBBLE = 15;  // coins one gives at most; a long chain leaves one
  var FEW = 45;  // coins: from here on no more bubbles
  var DIGITS = 45, AT_LAST = 20;  // seconds left when it gets careful for the last digits: if FEW are missing, always
  var UNKNOWN = 150, EXACT_CHAIN = 12;  // coins that may be missing at least for a skill never used
  var STARTS = 1200, AWAY = 700;  // ms until the animation of a skill has begun; longer without a look: it's still going on

  // How many coins are missing.
  function missing(coins) {
    var left = current.exact - coins;
    return current.every ? (left % current.every + current.every) % current.every : left;
  }
  var RETRIES = 3, RESTART = {x: 315, y: 1328}, GO_HOME = {x: 765, y: 1328};  // in the pause menu
  var ASKS = 5000, SPOTS = [[0.5, 0.5], [0.25, 0.65], [0.75, 0.65], [0.5, 0.8], [0.3, 0.35], [0.7, 0.35]];  // a skill that is dark for longer waits for a tap
  // Clockwise around the skill button. It fills like a clock, light blue on dark blue.
  var DIAL = [[0.26, 1], [0.78, 0.9], [1, 0.26], [1, -0.26], [0.9, -0.78], [0.26, -1], [-0.26, -1], [-0.78, -0.9], [-1, -0.26],
    [-1, 0.26], [-0.9, 0.78], [-0.26, 1]].map(function (at) { return {x: 160 + 80 * at[0], y: 1633 - 80 * at[1]}; });
  var HALF_FULL = 0.45;  // from here on no more bubbles and own ones, if the skill may not be used again
  var NEEDS = 12, NEARLY = 0.8;  // own Tsums that fill the skill, a few more with most; no fuller than that, bubbles add some

  // How full the skill is, 0 to 1.
  Tsum.prototype.skillFilled = function () {
    var img = this.screenshot(), filled = 0;
    DIAL.forEach(function (at, i) {
      var c = this.getColor(img, at);
      if (c.g > 150 && c.b > 170 && c.r < 130 || c.r > 200 && c.b < 110) filled = (i + 1) / DIAL.length;
    }, this);
    releaseImage(img);
    return filled;
  };

  // Some skills only change Tsums into own ones. Those give no coins until they are linked, so it doesn't matter when
  // the skill gets full. Only not at the end: after the round the game would use it and link them all.
  // Known for the Tsum: a skill that waits for a tap also seems to give nothing.
  function harmless() { return !!current.changes; }

  // The own chains that don't fill the skill, shorter if needed.
  Tsum.prototype.safeOwn = function (board, others, least) {
    if (harmless() && __secondsLeft() > USABLE) return board.chains.filter(function (chain) { return others.indexOf(chain) < 0; });
    var own = board.likely === '-1' ? [] : board.chains.filter(function (chain) { return others.indexOf(chain) < 0; });
    var known = this.exact && this.exact.skill, coins = __coinsNow();
    if (known && coins >= 0 && missing(coins) > known + 20) return own;  // there's room for the skill once more
    var filled = own.length ? this.skillFilled() : 1, most = Math.floor((NEARLY - filled) * NEEDS);
    // Enough to do without them. But if they are never linked, half of the board is own ones and it takes too long.
    if (filled > HALF_FULL && others.some(function (chain) { return chain.length > 3; })) return [];
    if (Math.min(most, own.length && own[0].length) < (least || 3) || Date.now() - (this.exact && this.exact.own || 0) < ARRIVE) return [];
    if (this.exact) this.exact.own = Date.now();
    return own.slice(0, 1).map(function (chain) { return chain.slice(0, most); });
  };

  // The finger can take Tsums along that are in between, and a giant one counts for five. If that gives more than `room`
  // coins, going back takes them out again. Returns how many it has in the end.
  Tsum.prototype.linkCounted = function (path, room) {
    var count = function (held) { return __countChain(this.playOffsetX, this.playOffsetY, this.playWidth, this.playHeight, held); }.bind(this);
    count(false);
    var at = this.holdTsums(path, true), most = 3, linked;
    while (GAINS[most + 1] <= room) most++;
    for (var last = path.length - 1; last > 0; last--) {
      this.sleep(LOOK);  // the game draws the coins
      linked = count(true);
      if (linked <= most) break;
      at = this.holdTsums([path[last], path[last - 1]], false);
    }
    tapUp(at.x, at.y, 10);
    return linked;
  };

  // Long chains cut into short ones: from 7 on they leave a bubble, whose coins nobody can plan.
  function pieces(chains, longest) {
    var found = [];
    chains.forEach(function (chain) {
      for (var i = 0; i === 0 || chain.length - i >= 3; i += longest) found.push(chain.slice(i, i + longest));
    });
    return found;
  }

  function notOwn(board) {
    if (board.likely === '-1') return [];  // no idea which ones they are
    return board.chains.filter(function (chain) { return board.likely === undefined || chain[0].tsumIdx !== board.likely; });
  }

  // For a certain number of coins. false: play as usual. One skill can give more than everything else together, so it's
  // used first of all, while the most are missing, and again if there is room for it. Without room the own ones that fill
  // it aren't linked.
  Tsum.prototype.playExactly = function (board, ready) {
    var last = this.exact = this.exact || {seen: 0}, coins = __coinsNow(), now = Date.now();
    if (exactly() && coins > current.exact) {
      last.over = last.over || now;  // a misread number doesn't stay that long
      last.lost = now - last.over > SURELY;
      this.sleep(LOOK);
      return true;
    }
    if (coins >= 0) last.over = 0;
    if (current.every && !last.near) {
      var time = __secondsLeft();
      last.near = time <= AT_LAST || coins >= 0 && time <= DIGITS && missing(coins) <= FEW;
      if (!last.near) return false;
    }
    if (last.near) {
      this.linkToExactly(board, ready);
      return true;
    }
    if (coins < 0 || coins < last.seen && !(last.lower && now - last.lower > 2000)) {  // misread
      last.lower = last.lower || now;
      this.sleep(LOOK);
      return true;
    }
    last.lower = 0;
    last.seen = coins;
    var left = missing(coins);
    if (last.fired) {
      if (now - last.looked > AWAY || now - last.fired < STARTS || coins !== last.coins) last.back = now;
      last.coins = coins;
      last.looked = now;
      if (now - last.back > (coins - last.before < FEW_COINS ? NOTHING : SURELY)) {
        last.skill = Math.max(last.skill || 0, coins - last.before + ONE_BUBBLE * Math.max((this.gameBubbles || []).length - last.bubbles, 0));
        last.fired = 0;
        last.nothing = !harmless() && last.skill < FEW_COINS;
        if (last.nothing) last.skill = UNKNOWN;
        log('Coins: ' + coins + ', the skill gave ' + (coins - last.before));
      }
    }
    if (coins !== last.still) {
      last.still = coins;
      last.changed = now;
    }
    if (ready && last.skill === undefined && !last.fired && now - last.changed < COUNTED) {  // the last chains' coins first
      this.sleep(LOOK);
      return true;
    }
    var room = !last.fired && (harmless() || left >= (last.skill === undefined ? UNKNOWN : last.skill + 20));
    if (ready && !last.fired) {  // it's used after the round otherwise: rather now, while the most are missing
      this.tap(Button.gameSkill1, 10);
      last.fired = last.skill === undefined ? now : 0;
      last.looked = last.back = now;
      last.before = coins;
      last.bubbles = (this.gameBubbles || []).length;
      return true;
    }
    if (last.fired) {  // how much that alone gives
      this.sleep(LOOK);
      return true;
    }
    if (left <= NEAR + ONE_BUBBLE * (this.gameBubbles || []).length) {  // they have to be popped too
      last.near = last.almost === coins;  // read twice
      last.almost = coins;
      this.sleep(LOOK);
      return true;
    }
    if (!room && exactly() && now - last.changed > BLOCKED) {  // it won't get better: most Tsums are own ones by now
      last.lost = last.blocked = true;
      return true;
    }
    var chains = notOwn(board);
    if (room) {
      var own = board.chains.filter(function (chain) { return chains.indexOf(chain) < 0; });
      // Threes give no coins: they only make room for the own ones, so that there's still room when the skill is full.
      chains = harmless() || last.nothing ? board.chains : own.concat(chains.map(function (chain) { return chain.slice(0, 3); }));
    } else chains = chains.concat(this.safeOwn(board, chains));
    // Bubbles clear own ones too, and a skill that gets full once more gives too many.
    var careful = left <= 2 * NEAR || !room && !harmless() && this.skillFilled() > HALF_FULL;
    if (chains.length) this.linkChains(pieces(chains, careful ? SHORT : EXACT_CHAIN), board);
    else if (board.likely !== '-1') this.tap(Button.gameRand, 60);
    this.sleep(playBetter.SETTLE);
    return true;
  };

  // Some skills wait until the player taps the board: once Sorcerer Mickey's did that for the rest of a round.
  Tsum.prototype.answerSkill = function () {
    var spot = SPOTS[this.answers = ((this.answers || 0) + 1) % SPOTS.length];
    var at = {x: this.playOffsetX + spot[0] * this.playWidth, y: this.playOffsetY + spot[1] * this.playHeight};
    this.tap(at, 30);
  };

  // After the round the game still pops the bubbles that are left, and uses the skill if it's full. So near the end there
  // must be no bubble any more, and the own ones aren't linked, they fill the skill.
  Tsum.prototype.linkToExactly = function (board, ready) {
    var coins = __coinsNow(), now = Date.now(), last = this.exact || {};
    this.exact = last;
    if (coins !== last.coins) {  // unreadable, or still counting
      if (coins >= 0) last.coins = coins;
      return this.sleep(LOOK);
    }
    var left = missing(coins), again = current.every && __secondsLeft() > AT_LAST / 2;  // too many only cost time
    if (coins !== last.expected && now - last.time < (left <= 2 * last.sum ? SURELY : COUNTED)) return this.sleep(LOOK);
    // Also one that may give too many: after the round it certainly would.
    var bubbles = (this.gameBubbles || []).slice(0, again ? 9 : left <= 0 ? 0 : left <= NEAR ? 1 : Math.max(Math.floor(left / ONE_BUBBLE), 1));
    var state = left + ' to go, bubbles: ' + (this.gameBubbles || []).length + (ready ? ', skill full' : '');
    if (state !== last.state) log('Coins: ' + coins + ', ' + state);
    last.state = state;
    if (bubbles.length || ready) {
      if (ready) this.tap(Button.gameSkill1, 10);
      this.gameBubbles = bubbles;
      if (bubbles.length) this.popGameBubbles();
      last.time = Date.now();
      last.sum = left;
      last.expected = -1;
      return;
    }
    if (left <= 0) return this.sleep(SETTLE);  // done, or too many
    var few = left <= FEW, longest = few ? 5 : SHORT, lengths = [], sum = 0;
    var chains = notOwn(board);
    // Threes give no coins, can catch a fourth one, and the new Tsums can be own ones. Near the end there's only one, when
    // nothing else is left. Of the own ones only if the fan didn't help: they fill the skill for nothing.
    chains = chains.concat(this.safeOwn(board, chains, few && !last.fanned ? 4 : 3));
    var gives = chains.some(function (chain) { return chain.length > 3; });
    pieces(chains, longest).forEach(function (chain) {
      var most = chain.length;
      var all = function () { return GAINS[most]; };
      while (most >= 3 && sum + all() > left) most--;
      if (most < 3 || few && most === 3 && (gives || lengths.length)) return;
      lengths.push(most);
      if (few) return sum += GAINS[Math.min(this.linkCounted(chain.slice(0, most).map(place), left - sum), 10)];
      sum += all();
      var end = this.holdTsums(chain.slice(0, most).map(place), true);
      tapUp(end.x, end.y, 10);
    }, this);
    if (lengths.length) {
      last.fanned = false;
      log('Coins: ' + coins + ', chains of ' + lengths.join(', '));
    } else if (!chains.length && board.likely !== '-1') {
      this.tap(Button.gameRand, 60);
      last.fanned = true;
    }
    last.sum = sum;
    last.expected = few ? coins + sum : -1;  // otherwise room for the bubbles is in it
    last.time = Date.now();
  };

  // Fills the skill, then waits with it until enough own ones are saved or nothing else can be cleared.
  Tsum.prototype.changeOthers = function (board, ready, barren) {
    if (ready && !full && !changed) return full = true;  // plan again: from now on the own ones are saved
    if (changed) full = ready;  // the tap didn't work
    var count = board.filter(function (t) { return t.tsumIdx === board.mine; }).length;
    var missing = current.want + SPARE - count - tsum.change;
    if (!full || !changed && missing > (barren ? SOME : 0) && __secondsLeft() > CHANGE_UNTIL) return false;
    log('Used the skill with ' + count + ' saved');
    this.tap(Button.gameSkill1, 10);
    this.sleep(playBetter.CHANGES);
    full = false;
    changed = Date.now();
    return true;
  };

  var upstreamUse = Tsum.prototype.useSkill;
  Tsum.prototype.useSkill = function (board) {
    if (!on || !tsum || !tsum.skill || this.noSkillLastFeverSec > 0) return upstreamUse.call(this, board);
    if (!this.skillReady()) return false;
    log(this.logs.useSkill);
    return tsum.skill.call(this, board);
  };

  Tsum.prototype.skillReady = function () {
    var img = this.screenshot();
    try {
      return this.checkSkillReadiness(img, Button.gameSkill1) === 'active';
    } finally {
      releaseImage(img);
    }
  };

  // A long chain takes a second to clear, but popping a bubble right after it finishes it at once
  // (ボムキャンセル). So one bubble is kept for that.
  // Counts what is really linked while the finger is held, and links more until it's enough. Returns how many.
  Tsum.prototype.linkExactly = function (path) {
    // A very long one in parts: what the game skips can only be linked while the finger is still near.
    var part = current.want ? PART : 99, repairs = current.want ? 16 : REPAIRS, tried = Math.min(part, path.length);
    this.careful = !!current.want;
    var at = this.holdTsums(path.slice(0, part), true), count = 0;
    for (var i = 0; i <= repairs && this.isRunning; i++) {
      this.sleep(LOOK);  // the game draws the links
      var check = JSON.parse(__checkChain(this.playOffsetX, this.playOffsetY, this.playWidth, this.playHeight, part < 99 ? tried : 0,
        current.want && __secondsLeft() > DEAD_END ? current.want : 0));
      count = check.linked;
      // After the hint of the game the others can look linked too. The game counts one coin less than that at most.
      if (current.want && check.shown > 3) count = Math.min(count, check.shown + 1);
      // shown may be one too many. In the last second letting go is better than going on.
      if (current.want && (check.shown > current.want || __secondsLeft() <= 1)) {
        count = Math.max(count, check.shown - 1);
        break;
      }
      if (count < 2 || count >= (current.want || current.least) || i === repairs) break;
      var more = check.path.slice(0, Math.min(current.most - count, part) + check.back.length);
      if (more.length <= check.back.length) break;
      if (check.back.length > 1) {  // out of a dead end: the game takes back one after the other
        log('Dead end at ' + count + ', back ' + check.back.length + ', then ' + (check.path.length) + ' more');
        var gone = this.goBack([check.end].concat(check.back));
        if (gone < check.back.length) {
          log('Only ' + gone + ' of them went back');
          tried = __keepLinks(check.length - gone);
          continue;
        }
        at = this.holdTsums(check.back.slice(-1).concat(more), false);
      } else at = this.holdTsums(check.back.concat(more), false);
      tried = check.length - check.back.length + more.length;
    }
    this.careful = false;
    tapUp(at.x, at.y, 10);
    return count;
  };

  // Takes the last ones out of the held chain, one after the other: places[0] is its end. Now and then the game misses
  // one, and going on from the wrong one would link nothing. Returns how many are really out.
  Tsum.prototype.goBack = function (places) {
    var count = function () { return __countChain(this.playOffsetX, this.playOffsetY, this.playWidth, this.playHeight, true); }.bind(this);
    for (var i = 1, before = count(); i < places.length; i++) {
      for (var look = 0, now = before; now >= before && look < 6; look++) {
        if (look % 2 === 0) this.holdTsums([places[i - 1], places[i]], false);
        this.sleep(UNDO);
        now = count();
      }
      if (now >= before) break;
      before = now;
    }
    return i - 1;
  };

  // A chain that is still there after it was linked twice isn't one: two look-alikes, or something is in between. The app
  // tried such chains until the end of the round, and never mixed the Tsums. Cuts them where that happened.
  var TRIES = 2, STILL = 0.03, FORGET = 2500;  // of the width of the board; ms after which the Tsums have moved on
  Tsum.prototype.withoutFailed = function (paths, board) {
    var now = Date.now(), found = [];
    var tried = this.tried = (this.tried || []).filter(function (link) { return now - link.time < FORGET; });
    function near(a, b) { return Math.abs(a[0] - b[0]) < STILL && Math.abs(a[1] - b[1]) < STILL; }
    paths.forEach(function (path) {
      if (path.saved) return found.push(path);
      var part = [path[0]], links = [];
      function done() { if (part.length >= 3) { found.push(part); links.forEach(function (link) { link.times++; }); } }
      for (var i = 1; i < path.length; i++) {
        var a = place(path[i - 1]), b = place(path[i]);
        var link = tried.filter(function (l) { return near(l.a, a) && near(l.b, b) || near(l.a, b) && near(l.b, a); })[0];
        if (!link) tried.push(link = {a: a, b: b, times: 0});
        link.time = now;
        if (link.times >= TRIES) {
          done();
          part = [];
          links = [];
        } else links.push(link);
        part.push(path[i]);
      }
      done();
    });
    return found;
  };

  Tsum.prototype.linkChains = function (paths, board) {
    var bubbles = this.gameBubbles, keep = paths.length ? 1 : 0;
    paths.forEach(function (path) {
      var saved = current.least && (path.saved || path.length >= current.least), end;
      if (saved) {
        var count = this.linkExactly(path.map(place));
        if (current.last) current.last.over = true;
        else if (count >= (current.want || current.least)) linkedFor++;
        log('Chain of ' + count + ' for the mission, ' + path.length + ' planned');
        freed = Date.now();
        full = changed = false;
      } else {
        end = this.holdTsums(path.map(place), true);
        tapUp(end.x, end.y, 10);
      }
      if (path.length >= LONG) keep = saved && current.hold ? 0 : Math.max(bubbles.length - 1, 0);
      var button = tsum && !saving() && !changing() && !exactly() && value(this, tsum.mash);
      if (button) {
        this.tap(button === true ? Button.gameSkill1 : button, 10);
        this.mashed = Date.now();
      }
    }, this);
    if (!this.clearBubbles) return saving() || changing() || exactly() || this.maybeAutoTapSkill(board);
    if (current.fever) keep = __fever() < 0 ? 0 : Math.min(bubbles.length, 4);  // they are for filling the bar
    else if (saving()) keep = Math.max(keep, Math.min(bubbles.length, 4));
    else if (tsum && tsum.keep) keep = tsum.keep.call(this, bubbles);
    // After the round the game pops the ones that are left one by one, 3 seconds each.
    var most = GameBubbleConfig.maxTaps;
    if (__secondsLeft() <= ENDS) {
      keep = 0;
      GameBubbleConfig.maxTaps = 99;
    }
    this.gameBubbles = bubbles.slice(0, Math.max(bubbles.length - keep, 0));
    this.popGameBubbles();
    GameBubbleConfig.maxTaps = most;
    if (!saving() && !changing() && !exactly()) this.maybeAutoTapSkill(board);
  };

  Tsum.prototype.linkAll = function (paths) {
    paths.forEach(function (path) {
      var end = this.holdTsums(path, true);
      tapUp(end.x, end.y, 10);
    }, this);
  };

  // Pops the lowest ones: Gastons are above, the others below. Returns their places.
  Tsum.prototype.popBubbles = function (count) {
    if (!this.clearBubbles || count < 1) return [];
    this.gameBubbles = this.gameBubbles.sort(function (a, b) { return b.y - a.y; }).slice(0, count);
    var places = this.gameBubbles.map(function (b) {
      return [b.x / this.playResizeWidth, b.y / this.playResizeHeight];
    }, this);
    this.popGameBubbles();
    return places;
  };

  // Links the Tsums without letting go; returns where the finger is. The places are 0-1 on the board.
  Tsum.prototype.holdTsums = function (path, begin) {
    var way = this.careful ? {time: 32, steps: 5} : playBetter.finger(), at, from;
    path.forEach(function (place, i) {
      at = {x: Math.floor(this.playOffsetX + place[0] * this.playWidth),
            y: Math.floor(this.playOffsetY + place[1] * this.playHeight)};
      if (i === 0) {
        if (begin) tapDown(at.x, at.y, way.time);
        moveTo(at.x, at.y, begin ? 0 : way.time);
      } else {
        glide(from.x, from.y, at.x, at.y, way.time, way.steps);
      }
      from = at;
    }, this);
    return at;
  };

  var upstreamConfirm = Tsum.prototype.confirmGameOver;
  Tsum.prototype.confirmGameOver = function () { return on ? this.isOver() : upstreamConfirm.call(this); };

  Tsum.prototype.isOver = function () {
    // Whatever a skill shows, the pause button is yellow during a round and blue after it.
    for (var blue = 0, look = 0; look < 6 && this.isRunning; look++) {
      var button = __pauseButton();
      if (button === 'yellow') return false;
      blue = button === 'blue' ? blue + 1 : 0;
      if (blue === 2) return this.findPage(1, 0) !== 'GamePause';
      this.sleep(150);
    }
    if (this.handleLongSkillAnimations) return upstreamConfirm.call(this);
    this.sleep(500);
    var page = this.findPage(1, 2500);
    return page !== 'GamePlaying' && page !== 'GamePause';
  };

  function place(t) {
    var half = Config.tsumWidth / 2;
    return [(t.x + half) / Config.screenResize, (t.y + half) / Config.screenResize];
  }

  // The chains that these bubbles don't clear anyway.
  function awayFrom(paths, bubbles) {
    return paths.filter(function (path) {
      return bubbles.every(function (b) {
        return path.every(function (p) { return Math.abs(p[0] - b[0]) > 0.25 || Math.abs(p[1] - b[1]) > 0.25; });
      });
    });
  }

  // The button with the fan is another one in a round with a "+" Tsum. The app took that for an unknown page.
  ['GamePlaying480x800', 'GamePlayingLastSeconds', 'GamePlaying'].forEach(function (name) {
    var page = Page[name], pause = page.colors[0];
    var fan = {x: 850, y: 1620, r: pause.r, g: pause.g, b: pause.b, match: true, threshold: pause.threshold};
    Page[name + 'Plus'] = {name: page.name, colors: page.colors.slice(0, 2).concat(fan), back: page.back, next: page.next};
  });

  function isPlaying(ts, img) {
    return Object.keys(Page).some(function (key) {
      var page = Page[key];
      return (page.name === 'GamePlaying' || page.name === 'GamePause') && page.colors.every(function (c) {
        return (absColor(c, ts.getColor(img, c)) < c.threshold) === c.match;
      });
    });
  }

  // The board in the upstream format, with the planned chains in `chains`.
  Tsum.prototype.scanBoardQuick = function () {
    if (!on) return upstreamScan.call(this);
    var bubbles = JSON.parse(__findBubbles(this.playOffsetX, this.playOffsetY, this.playWidth, this.playHeight));
    this.gameBubbles = bubbles.map(function (b) {
      return {x: b[0] * this.playResizeWidth, y: b[1] * this.playResizeHeight};
    }, this);
    var half = Config.tsumWidth / 2, goal = aim();
    var read = JSON.parse(__planChains(this.playOffsetX, this.playOffsetY, this.playWidth, this.playHeight, !!(tsum && tsum.onlyLong),
      !!(tsum && tsum.ownFirst), JSON.stringify(tsum && value(this, tsum.head) || null), tsum && value(this, tsum.reach) || 0,
      tsum && tsum.glow || '', tsum && value(this, tsum.any) || 0, goal.least || 0, goal.most || 0, goal.short || 0, !!(tsum && tsum.ice), !!goal.mine));
    var board = read.tsums.map(function (t) {
      return {tsumIdx: String(t[2]), x: t[0] * Config.screenResize - half, y: t[1] * Config.screenResize - half};
    });
    board.dark = read.dark;
    current = goal;
    board.red = read.red;
    board.still = read.still;
    board.ice = read.ice;
    board.mine = String(read.mine);
    board.likely = String(read.likely);
    board.chains = read.chains.map(function (chain) {
      return chain.map(function (i) { return board[i]; });
    });
    if (read.saved) board.chains[0].saved = true;  // giant Tsums count more than the length tells
    return board;
  };

  calculatePaths = function (board, logs) {
    return board.chains ? board.chains.slice() : upstreamPaths(board, logs);
  };
})();
