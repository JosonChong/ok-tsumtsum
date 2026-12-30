// Elsa エルサ: freezes the lowest Tsums, about 20. A tap clears all ice that touches, as one chain. For missions with a
// long chain the ice stays until a second or third skill has made it big enough.
(function () {
playBetter.tsums.elsa = {
  skillType: 'block_elsa_s',
  ownFirst: true,
  ice: true,
  keep: function (bubbles) { return playBetter.ice() ? bubbles.length : Math.min(bubbles.length, 1); },  // they break the ice
  roundStart: function () { this.frozenSince = 0; },

  look: function (board) {
    var want = playBetter.ice() * playBetter.elsa.seen, ice = board.ice, late = __secondsLeft() <= playBetter.elsa.late;
    if (!ice || ice.count < playBetter.elsa.few || want && ice.count < want && !late) return false;
    this.tap({x: Math.floor(this.playOffsetX + ice.x * this.playWidth), y: Math.floor(this.playOffsetY + ice.y * this.playHeight)}, 10);
    if (want) log('Tapped the ice: ' + ice.count + ' seen');
    if (want && ice.count >= want) playBetter.linked();
    this.sleep(playBetter.elsa.breaks);
    return true;
  },

  skill: function (board) {
    // Only ice that touches counts together, so what is falling has to lie still first. Bubbles aren't frozen.
    if (playBetter.ice()) {
      if (!board.ice || board.ice.count < playBetter.elsa.few) this.popGameBubbles();
      this.sleep(playBetter.elsa.settle);
    }
    this.tap(Button.gameSkill1, 10);
    this.sleep(playBetter.elsa.freezes);
    return true;
  }
};

// `few`: less ice than this isn't worth a tap. `seen`: part of the ice that the app finds. `late`: seconds left when it's tapped, whatever there is. In ms: `breaks`: until
// the ice is gone, `settle`: until all have fallen, `freezes`: how long her animation takes.
playBetter.elsa = {few: 6, seen: 0.9, late: 5, breaks: 400, settle: 700, freezes: 1800};
})();
