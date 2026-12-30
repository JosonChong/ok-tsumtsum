// Cinderella シンデレラ, for score: 20 of her fill the skill. Then for about 4 seconds all Tsums can be linked with each
// other, up to 12 at a time, as often as one is fast enough. Chains of 9 to 12 sometimes leave a time bubble: 2 more seconds.
(function () {
playBetter.tsums.cinderella = {
  skillType: 'block_cinderella_s',
  mash: true,
  ownFirst: true,
  any: function () { return this.anyUntil > Date.now() ? playBetter.cinderella.most : 0; },
  roundStart: function () { this.anyUntil = 0; this.frozen = null; },

  skill: function (board, started) {
    for (var i = 0, ready = !started; ready && i < 8 && this.isRunning; i++) {  // no reaction while others clear
      this.tap(Button.gameSkill1, 10);
      this.sleep(playBetter.LOOK);
      ready = this.skillReady();
    }
    if (ready) return false;
    while (cycle.call(this, started) && this.isRunning) {  // the next skill has started already
      log(this.logs.useSkill);
      __tilt('down');
      started = Date.now();
    }
    return true;
  }
};

// One skill, and filling the next one. Has that one started?
function cycle(started) {
  var way = playBetter.cinderella, chains = [], wait = Date.now() + 4000, begun = 0, board;
  if (this.frozen) {  // the first chains are known before the board is released
    this.sleep(this.frozen.until - Date.now());
    begun = Date.now();
    this.frozen.chains.forEach(function (chain, i, all) {
      if (i === all.length - 1) __lookSoon(chain.length * playBetter.finger().time - way.ahead);
      this.linkAll([chain]);
      chains.push(chain.length);
    }, this);
    this.frozen = null;
  } else if (!started) while (this.isRunning && !this.scanBoardQuick().dark && Date.now() < wait - 2500);  // it begins a moment later
  this.anyUntil = (begun || wait) + way.time;
  board = this.scanBoardQuick();
  while (this.isRunning && Date.now() < (begun ? this.anyUntil : wait)) {
    if (board.dark) {
      if (begun && Date.now() - begun > way.time / 2) break;
      begun = 0;  // still her animation, which has bright moments
    } else {
      if (!begun) {
        begun = Date.now();
        this.anyUntil = begun + way.time;
      }
      board.chains.forEach(function (chain, i) {  // all of them from one look, see plan_any in board.py
        if (Date.now() > this.anyUntil) return;
        if (i === board.chains.length - 1) __lookSoon(chain.length * playBetter.finger().time - way.ahead);
        this.linkAll([chain.map(playBetter.place)]);
        chains.push(chain.length);
      }, this);
    }
    board = this.scanBoardQuick();
  }
  this.anyUntil = 0;
  log('Cinderella: chains ' + chains.join(' '));

  // The board freezes for 2 seconds. Then the bubbles, which start the next fever, 5 more seconds, and nearly fill
  // the skill again.
  this.sleep(way.freezes);
  var known = [];
  for (wait = Date.now() + 4000; this.isRunning && (board = this.scanBoardQuick()).dark && Date.now() < wait;) {
    // Nothing moves while it's dark. Pressed again and again, they pop as soon as the game takes touches again. They
    // change their color all the time, and not every look finds all of them.
    this.gameBubbles.forEach(function (b) {
      if (known.every(function (k) { return Math.abs(k.x - b.x) + Math.abs(k.y - b.y) > this.playResizeWidth * 0.06; }, this)) known.push(b);
    }, this);
    this.gameBubbles = known.slice();
    popBubbles.call(this, way);
  }
  for (wait = Date.now() + way.popping; this.isRunning && !board.dark && Date.now() < wait;) {
    popAll.call(this, board, way);
    board = this.scanBoardQuick();
    if (board.still && this.mashed && Date.now() - this.mashed < 1500) {  // a tap has started the skill
      return freeze.call(this, way);
    }
  }
  return false;
}

// Nothing moves for about half a second before the skill: time to plan the first chains.
function freeze(way) {
  var plan = JSON.parse(__planFrozen(this.playOffsetX, this.playOffsetY, this.playWidth, this.playHeight, way.most, way.still));
  if (!plan) return false;  // the round is over, other pages are dark too
  this.mashed = 0;
  this.frozen = {chains: plan, until: Date.now() + way.still};
  return true;
}

// Those with the most of her own Tsums around first, and only ones that lie apart: next to each other they clear the same Tsums. The others follow when new ones have fallen in.
function popBubbles(way, own, all) {
  var size = [this.playResizeWidth, this.playResizeHeight];
  var bubbles = this.gameBubbles.map(function (b) { return [b.x / size[0], b.y / size[1]]; })
    .map(function (b) { return [b[0], b[1], own ? own.filter(function (t) { return far(t, b) < way.blast; }).length : 0]; })
    .sort(function (a, b) { return b[2] - a[2]; })
    .reduce(function (apart, b) {
      return apart.every(function (a) { return all || far(a, b) > way.apart; }) ? apart.concat([b]) : apart;
    }, []);
  bubbles.forEach(function (b) {
    tap(Math.floor(this.playOffsetX + b[0] * this.playWidth), Math.floor(this.playOffsetY + b[1] * this.playHeight), way.press);
    sleep(way.between);
  }, this);
  return bubbles;
}
// Pops bubbles, which help to fill the skill. Meanwhile links her own Tsums that no bubble reaches. If there are none, links others.
function popAll(board, way) {
  if (this.skillReady()) {  // bubbles are in the way during the skill
    popBubbles.call(this, way, null, true);
    this.tap(Button.gameSkill1, 10);
    this.mashed = Date.now();
    return;
  }
  var bubbles = popBubbles.call(this, way, board.filter(function (t) { return t.tsumIdx === board.mine; }).map(playBetter.place));
  var linked = (this.linked || []).filter(function (l) { return Date.now() - l.time < way.fades; });
  var chains = board.chains.filter(function (chain) {
    return chain.map(playBetter.place).every(function (t) {
      return bubbles.every(function (b) { return far(t, b) > way.blast; })
        && linked.every(function (l) { return far(t, l.at) > 0.035; });  // still seen while it disappears
    });
  });
  var own = chains.filter(function (chain) { return chain[0].tsumIdx === board.mine; });
  (own.length ? own : chains).slice(0, way.links).forEach(function (chain) {
    var path = chain.map(playBetter.place);
    this.linkAll([path]);
    path.forEach(function (t) { linked.push({at: t, time: Date.now()}); });
  }, this);
  this.linked = linked;
  if (bubbles.length < this.gameBubbles.length) return;  // first those that are left, then the skill
  this.tap(Button.gameSkill1, 10);
  this.mashed = Date.now();
}
function far(a, b) { return Math.sqrt(Math.pow(a[0] - b[0], 2) + Math.pow(a[1] - b[1], 2)); }

// In ms: how long the skill lasts, how long before the end of a chain the next picture is taken, how long until the board
// freezes, for how long the skill is filled this way, how long a bubble is pressed and the time until the next one.
// `most`: Tsums in a chain. `blast`: how far a bubble reaches, `apart`: from one to the
// next that is popped with it, as parts of the board. `links`: chains per look. `fades`: how long linked Tsums
// can still be seen. `still`: from the first look at the frozen board until it is released.
playBetter.cinderella = {time: 4100, most: 12, ahead: 110, freezes: 500, popping: 5000, press: 12, between: 18, blast: 0.2, apart: 0.3,
  links: 2, fades: 450, still: 450};
})();
