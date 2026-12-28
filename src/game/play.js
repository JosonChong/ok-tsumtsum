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
  var ENDS = 4;  // seconds left when the last bubbles are popped
  var RESULTS = 30000;  // ms after a round in which unknown screens are its bonus and results, 9 to 24 s
  var SETTLE = 200;  // ms after linking, for Tsums to start falling
  var MASHED = 4000;  // ms after a tap on the skill button; the animation is bright first, then dark
  var LOOK = 130;  // ms between two looks that are compared: pictures come faster than Tsums move

  playBetter = function (value) { on = !!value; };

  // How to move from one Tsum to the next: ms, and in how many steps. If the finger just jumps, the
  // game can miss a Tsum, and one gap ends the chain.
  playBetter.finger = function () { return {time: 20, steps: 4}; };

  start = function (settings) {
    playBetter(settings.betterPlay);
    unlock = !!settings.unlockWhenSeen;
    fresh = !!settings.autoPlayGame;
    own = settings.skillType;
    forced = settings.playStyle || (settings.overrideSkillType ? 'any' : '');
    var name = forced || __lastTsum();
    settings.skillType = useTsum(name);
    settings.skillLevel = __skillLevel(name) || settings.skillLevel;
    return upstreamStart(settings);
  };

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
  //   glow              during the skill different Tsums can be linked together: the outline is 'green' or 'gold'
  //   reach()           how far apart it can be linked now, 0: as usual
  playBetter.tsums = {};
  playBetter.BURST = {  // any Tsum whose skill only has to be started
    mash: function () { return !(this.noSkillLastFeverSec > 0); },
    ownFirst: true
  };
  function value(game, option) { return typeof option === 'function' ? option.call(game) : option; }
  playBetter.LOOK = LOOK;
  playBetter.SETTLE = 100;  // after linking; no pause at all or 200 ms clears no more
  playBetter.BARREN = 6;  // looks without a chain until the Tsums are mixed
  playBetter.LONG = LONG;
  playBetter.awayFrom = awayFrom;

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
    if (looking && page && page.name === 'FriendPage') {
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
    upstreamItems.call(this);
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
      } else if (page === 'ProfilePage' && Date.now() < counting) {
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
    this.goGamePlayingPage();
    looking = false;
    if (resumed && !forced) wearing(this, __tsumInRound());
    log(this.logs.fastGaming);
    __newRound(this.tsumCount);
    if (resumed) __dontCount();  // only a part of it, and nobody knows what its items cost
    __tilt('down');  // with the gyro option of the game on, Tsums would float without this
    try {
      if (tsum && tsum.roundStart) tsum.roundStart.call(this);
      this.playRound();
    } finally {
      __endRound();
    }
  };

  // Upstream's round takes three screenshots per look at the board. Here one does for everything.
  Tsum.prototype.playRound = function () {
    var burst = this.skillType === 'burst' || this.skillType === 'burst_bubbles';
    var barren = 0, upright = Date.now();
    this.red = null;
    for (this.runTimes = 0; this.isRunning; this.runTimes++) {
      var img = this.screenshot(), playing = isPlaying(this, img);
      var ready = playing && this.skillType !== 'no_skill'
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
        this.sleep(SETTLE);
        continue;
      }
      if (tsum && tsum.look && tsum.look.call(this, board)) continue;
      if (ready && burst && !(this.noSkillLastFeverSec > 0)) {
        this.tap(Button.gameSkill1, 10);
      } else if (ready && this.useSkill(board)) {
        continue;  // the board has changed
      }

      var paths = calculatePaths(board, this.logs);
      this.linkChains(paths, board);
      barren = paths.length ? 0 : barren + 1;
      if (!ready && (barren >= playBetter.BARREN || (this.useFan && this.runTimes % 4 === 3))) {
        this.tap(Button.gameRand, 60);
        this.tap(Button.gameRand, 60);
        barren = 0;
      }
      this.sleep(playBetter.SETTLE);
    }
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
  Tsum.prototype.linkChains = function (paths, board) {
    var bubbles = this.gameBubbles, keep = paths.length ? 1 : 0;
    paths.forEach(function (path) {
      var end = this.holdTsums(path.map(place), true);
      tapUp(end.x, end.y, 10);
      if (path.length >= LONG) keep = Math.max(bubbles.length - 1, 0);
      var button = tsum && value(this, tsum.mash);
      if (button) {
        this.tap(button === true ? Button.gameSkill1 : button, 10);
        this.mashed = Date.now();
      }
    }, this);
    if (!this.clearBubbles) return this.maybeAutoTapSkill(board);
    if (tsum && tsum.keep) keep = tsum.keep.call(this, bubbles);
    // After the round the game pops the ones that are left one by one, 3 seconds each.
    var most = GameBubbleConfig.maxTaps;
    if (__secondsLeft() <= ENDS) {
      keep = 0;
      GameBubbleConfig.maxTaps = 99;
    }
    this.gameBubbles = bubbles.slice(0, Math.max(bubbles.length - keep, 0));
    this.popGameBubbles();
    GameBubbleConfig.maxTaps = most;
    this.maybeAutoTapSkill(board);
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
    var way = playBetter.finger(), at, from;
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
    var half = Config.tsumWidth / 2;
    var read = JSON.parse(__planChains(this.playOffsetX, this.playOffsetY, this.playWidth, this.playHeight, !!(tsum && tsum.onlyLong),
      !!(tsum && tsum.ownFirst), JSON.stringify(tsum && value(this, tsum.head) || null), tsum && value(this, tsum.reach) || 0,
      tsum && tsum.glow || ''));
    var board = read.tsums.map(function (t) {
      return {tsumIdx: String(t[2]), x: t[0] * Config.screenResize - half, y: t[1] * Config.screenResize - half};
    });
    board.dark = read.dark;
    board.red = read.red;
    board.chains = read.chains.map(function (chain) {
      return chain.map(function (i) { return board[i]; });
    });
    return board;
  };

  calculatePaths = function (board, logs) {
    return board.chains ? board.chains.slice() : upstreamPaths(board, logs);
  };
})();
