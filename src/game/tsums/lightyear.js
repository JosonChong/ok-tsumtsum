// Captain Lightyear キャプテンライトイヤー: clears what is around a few taps. Two on the board, right and left,
// and then at the top edge, each time new Tsums are falling through there.
playBetter.tsums.lightyear = {
  skillType: 'block_cpt_ly_s',

  mash: true,
  ownFirst: true,

  skill: function (board, started) {
    for (var i = 0, ready = !started; ready && i < 8 && this.isRunning; i++) {  // no reaction while others clear
      this.tap(Button.gameSkill1, 10);
      this.sleep(playBetter.LOOK);
      ready = this.skillReady();
    }
    if (ready) return false;
    this.tap(Button.gameRand, 100);  // mix the board while he appears
    this.sleep(started ? Math.max(2130 - (Date.now() - started), 0) : 2000);
    playBetter.lightyear().slice(0, 2 + (this.skillLevel >= 2) + (this.skillLevel >= 4) + (this.skillLevel >= 6)).forEach(function (tap) {
      this.sleep(tap[0]);
      this.tap({x: tap[1], y: tap[2]}, 10);
    }, this);
    log('Lightyear: skill');
    this.sleep(200);
    return true;
  },

  // Bubbles take the place of Tsums. In 447 skills: 566 coins and 8.3 s to the next one with none on the board,
  // 485 coins and 9.9 s with 4 or 5. One may stay, for the next chain.
  keep: function (bubbles) { return Math.min(Math.max(bubbles.length - 1, 0), 1); }
};

// ms to wait, and where to tap. Measured, coins per skill: 540 like this. One in the middle and four at
// the top 360, the left one last 350, the top ones lower (y 530) 340, faster 500 or slower 510. Above y 414 a tap does not count. Emptying
// the whole board first matters most: then more fall at once.
playBetter.lightyear = function () {
  return [[0, 790, 1050], [50, 290, 1050], [500, 540, 414], [500, 540, 414], [550, 540, 414]];
};
