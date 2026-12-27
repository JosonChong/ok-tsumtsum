// Jedi Luke ジェダイルーク: cuts along each stroke. With the phone turned to 2 o'clock the Tsums pile up at
// the right edge, where he cuts, and new ones slide after them. Upright again for linking.
// The game needs its gyro option (ジャイロ機能) on for that.
(function () {
  // ms after the start of the skill: leaning right, the first touch (one before he has his lightsaber
  // doesn't count), no new stroke later than this. Then for each stroke: waiting and moving. The skill
  // counts what ends within 5.4 seconds.
  // Measured: a stroke of 0.7 seconds or more clears 25-30 Tsums, a quicker or shorter one 6-16, and
  // only big ones earn coins. The cut goes on in a straight line across the whole board. It must lean a
  // little, an exactly vertical one clears half as many. Diagonal, further left or right: fewer too.
  playBetter.luke = function () { return {lean: 1150, first: 1300, last: 4650, charge: 370, move: 350,
    from: [820, 1200], to: [850, 430]}; };

  playBetter.tsums.luke = {
    skillType: 'block_lukej_s',
    ownFirst: true,
    roundStart: function () { __installTilt(); },
    skill: function () {
      __tilt('right');  // turning right and down at once would take 5 seconds
      try {
        var t = playBetter.luke(), start = Date.now(), from = t.from, to = t.to;
        this.tap(Button.gameSkill1, 10);
        this.sleep(t.lean);
        __tilt('right', 'down');
        this.sleep(start + t.first - Date.now());
        while (this.isRunning && Date.now() - start < t.last) {
          tapDown(from[0], from[1], 20);
          this.sleep(t.charge);
          glide(from[0], from[1], to[0], to[1], t.move, Math.round(t.move / 25));
          tapUp(to[0], to[1], 20);
        }
      } finally {
        __tilt('down');
      }
      this.sleep(400);
      return true;
    }
  };
})();
