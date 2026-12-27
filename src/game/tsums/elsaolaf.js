// Elsa & Olaf エルサ&オラフ: two skills on one button. Olaf (28 Tsums) turns the background into a blue sky, and ice
// bubbles fall from then on. Elsa (13 Tsums) clears the middle. With 5 or more ice bubbles on the board she
// clears it several times in a row, for more coins each time.
(function () {
  var ELSA = {x: 72, y: 1664}, OLAF = {x: 252, y: 1648};
  playBetter.elsaolaf = function () { return {wait: 10000}; };  // ms until 5 have fallen

  function yellow(c) { return c.r > 200 && c.g > 130 && c.b < 90; }

  playBetter.tsums.elsaolaf = {
    skillType: 'no_skill',  // both are started here
    ownFirst: true,
    roundStart: function () { this.sky = 0; },
    look: function () {
      var img = this.screenshot(), elsa, olaf, sky;
      try {
        elsa = yellow(this.getColor(img, ELSA));
        olaf = yellow(this.getColor(img, OLAF));
        sky = this.getColor(img, {x: 300, y: 150});
      } finally {
        releaseImage(img);
      }
      if (sky.b > 225 && sky.g > 90 && sky.g < 150 && sky.r < 60) this.sky = this.sky || Date.now();
      else this.sky = 0;
      var fallen = !this.sky || Date.now() - this.sky >= playBetter.elsaolaf().wait || __secondsLeft() <= 4;
      var button = olaf && !this.sky ? OLAF : elsa && fallen ? ELSA : null;
      if (!button) return false;
      log(this.logs.useSkill, button === OLAF ? 'Olaf' : this.sky ? 'Elsa with ice' : 'Elsa');
      this.tap(button, 10);
      this.sleep(300);
      return true;
    }
  };
})();
