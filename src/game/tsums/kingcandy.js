// King Candy キャンディ大王: sweets fall over the frozen board, 2 to 5 of them. One that is touched on its way clears what is
// around it: 9 to 15 Tsums in the middle, which often leaves a time bubble, but only 3 to 5 if it gets to the bottom.
(function () {
var LINE = 0.55;  // so far down the board the finger waits for them, going from side to side
var LEFT = 0.08, RIGHT = 0.92, ACROSS = 130;  // ms from one side to the other: a sweet falls by less than its size
var COMES = 4000, FALLS = 8000;  // ms: until the first one at most, and until the last one is gone

// The sides of the screen are red while he is shown and white while sweets fall.
function white(game) {
  var img = game.screenshot(), count = 0;
  for (var y = 650; y <= 1350; y += 100) {
    [6, 1074].forEach(function (x) {
      var c = game.getColor(img, {x: x, y: y});
      if (c.g > 200 && c.b > 170) count++;
    });
  }
  releaseImage(img);
  return count >= 9;
}

playBetter.tsums.kingcandy = {
  skillType: 'burst',
  mash: playBetter.BURST.mash,
  ownFirst: true,
  skill: function () {
    var began = Date.now(), y = Math.floor(this.playOffsetY + LINE * this.playHeight), passes = 0;
    while (!white(this)) {
      if (!this.isRunning || Date.now() - began > COMES) return true;
      this.sleep(30);
    }
    began = Date.now();
    var ends = [LEFT, RIGHT].map(function (x) { return Math.floor(this.playOffsetX + x * this.playWidth); }, this);
    tapDown(ends[0], y, 10);
    do {
      glide(ends[passes % 2], y, ends[(passes + 1) % 2], y, ACROSS, 9);
      passes++;
    } while (this.isRunning && Date.now() - began < FALLS && (passes % 2 || white(this)));
    tapUp(ends[passes % 2], y, 10);
    log('King Candy: ' + passes + ' times across, ' + (Date.now() - began) + ' ms');
    return true;
  }
};
})();
