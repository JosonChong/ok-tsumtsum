// Gaston ガストン: his skill turns the board red, and then nearly only Gastons fall.
(function () {
  var LOOK = playBetter.LOOK, LONG = playBetter.LONG;
  var LAST_CHAIN = 4700;  // ms into Gaston's red phase: from here on hold it. One let go before this leaves time for another
  var STAGE = 8;  // the held chain is linked in parts of this size, with a new look after each
  var STUCK = 3;  // looks without one more link: that's all
  var MIXED = 12;  // more others than this on the board: first make room for Gastons
  var LAST_CHANCE = 6100;  // it's over at about 7500, take what there is

  playBetter.tsums.gaston = {
    skillType: 'burst',
    onlyLong: true,
    look: function (board) {
      if (!board.red) {
        this.red = null;
        return false;
      }
      playRed.call(this);
      return true;
    },
    keep: function () { return 3; }  // they clear the board for him when his skill starts
  };

  // While the board is red, nearly only Gastons fall, for about 4 seconds. Good players let it fill
  // up, link almost all of them and clear that at once with a bubble. Gastons only fill the skill
  // again when the red is over, so the last chain is held until then. The skill is used while that
  // chain is still clearing, so the board stays full of Gastons for the next time.
  function playRed() {
    var area = [this.playOffsetX, this.playOffsetY, this.playWidth, this.playHeight];
    var now = Date.now();
    if (!this.red) this.red = {start: now, waiting: now};
    var last = now - this.red.start > LAST_CHAIN, popped = [];
    var plan = JSON.parse(__planOne.apply(null, area));
    var enough = plan.still && plan.path.length >= (now - this.red.waiting < 1200 ? 15 : 7);
    if (!enough && !(now - this.red.start > LAST_CHANCE && plan.path.length >= 3)) {
      // The board fills up: use the time to clear others, Gastons fall in their place.
      if (plan.rest > MIXED && !last) popped = this.popBubbles(this.gameBubbles.length - 1);
      if (plan.path.length < 7 && !this.red.helped && plan.others.length) {
        this.red.helped = true;
        this.linkAll(playBetter.awayFrom(plan.others, popped));
      }
      this.sleep(LOOK);
      return;
    }
    if (!last && plan.rest > MIXED && plan.path.length >= 2 * LONG) {
      // Two chains make two bubbles, and those clear the others.
      var half = Math.floor(plan.path.length / 2);
      this.linkAll([plan.path.slice(0, half), plan.path.slice(half)].concat(plan.others));
      log('Gaston: two chains of ' + half + ', others ' + plan.rest);
      this.red.waiting = Date.now();
      this.red.helped = true;
      return;
    }
    // The last chain has time: look again on the way, so that it doesn't run into a corner.
    var stage = last ? STAGE : 99;
    var at = this.holdTsums(plan.path.slice(0, stage), true), check, bubbles, most = 0, stuck = 0, limit = Date.now() + (last ? 6500 : 1500), over = 0;
    for (var i = 0; this.isRunning && Date.now() < limit; i++) {
      this.sleep(LOOK);  // the game draws the links
      check = JSON.parse(__checkChain.apply(null, area));
      if (check.bubbles.length) bubbles = check.bubbles;
      if (check.linked < 2 && i === 0) break;  // began on something else
      stuck = check.linked > most ? 0 : stuck + 1;
      most = Math.max(most, check.linked);
      if (stuck >= STUCK) check.back = check.path = [];  // from one dead end to the other and back
      over = check.red ? 0 : over + 1;
      // The red fades a bit before the skill is over. After that only wait for a good way on.
      if (last && over >= 2 && check.path.length - check.back.length < 3) break;
      if (check.back.length) log('Gaston: ' + check.linked + ' linked, back ' + check.back.length + ', then ' + check.path.length + ' more');
      if (check.path.length && (last || i < 6)) at = this.holdTsums(check.back.concat(check.path.slice(0, stage)), false);
      else if (!last) break;
    }
    tapUp(at.x, at.y, 10);
    log('Gaston: linked ' + check.linked + ' of ' + plan.path.length + (last ? ', held' : ''));
    if (check.linked < 3) {
      this.sleep(LOOK);
      return;
    }
    if (last) {
      this.red = null;
      this.linkAll(JSON.parse(__restChains()));
      for (i = 0; i < 25 && this.isRunning; i++) {  // it can be used as soon as it's full
        this.tap(Button.gameSkill1, 10);
        this.sleep(50);
      }
    } else {
      if (bubbles) {
        this.gameBubbles = bubbles.map(function (b) {
          return {x: b[0] * this.playResizeWidth, y: b[1] * this.playResizeHeight};
        }, this);
      }
      popped = this.popBubbles(plan.rest > MIXED ? this.gameBubbles.length : 1);
      this.linkAll(playBetter.awayFrom(plan.others, popped));
      this.red.waiting = Date.now();
      this.red.helped = true;
      this.sleep(200);
    }
  }
})();
