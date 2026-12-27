// Rey & BB-8 レイ&BB-8: two skills, each with its half of the button. Rey clears a diagonal line, 14 of her
// fill it. BB-8 (28) makes Tsums link further for 6 seconds, and Rey used meanwhile clears more each
// time: a diagonal line, a cross and a big diagonal line. So Rey clears alone until BB-8 is half full,
// then she waits for him.
(function () {
  var REY = {x: 95, y: 1655}, BB8 = {x: 235, y: 1700};  // where to tap
  var REY_FULL = {x: 70, y: 1700}, BB8_FULL = {x: 265, y: 1640}, BB8_HALF = {x: 225, y: 1712};
  var REY_HEAD = [81, 1566, 76], BB8_HEAD = [172, 1621, 80];
  var TOGETHER = 13000;  // ms: his animation takes 3500, then 6 seconds and those of Rey

  playBetter.tsums.rey = {
    skillType: 'no_skill',  // the upstream script knows one button only
    ownFirst: true,
    roundStart: function () { this.together = 0; this.bb8Half = false; },

    look: function () {
      var img = this.screenshot(), color = [REY_FULL, BB8_FULL, BB8_HALF].map(function (p) { return this.getColor(img, p); }, this);
      releaseImage(img);
      var rey = yellow(color[0]), bb8 = yellow(color[1]);
      this.bb8Half = bb8 || color[2].r < 90 && color[2].g > 130 && color[2].b > 150;
      if (!rey) return false;
      if (together(this) || !this.bb8Half) {
        this.tap(REY, 10);
      } else if (bb8) {
        log('Rey & BB-8: together');
        this.tap(BB8, 10);
        this.together = Date.now();
      } else {
        return false;
      }
      this.sleep(playBetter.LOOK);
      return true;
    },

    mash: function () { return (together(this) || !this.bb8Half) && REY; },
    head: function () { return together(this) || this.bb8Half ? REY_HEAD : BB8_HEAD; },
    reach: function () { return together(this) ? playBetter.reyReach() : 0; }
  };
  playBetter.reyReach = function () { return 160; };  // 120: fewer coins

  function together(game) { return Date.now() - game.together < TOGETHER; }
  function yellow(c) { return c.r > 200 && c.g > 140 && c.b < 90; }
})();
