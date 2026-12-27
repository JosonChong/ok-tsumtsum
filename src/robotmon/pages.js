// Screens the upstream script doesn't know, in the format of its page-config.js. Loaded after it.

// The game's root warning (ルート化を検出) on BlueStacks at 1080x1920, 240 dpi. `back` presses
// 許可する (allow), like upstream's RootDetection* pages do on other emulators.
(function () {
  function rootWarning(name, top) {
    var white = function (x, y, match) {
      return {x: x, y: top + y, r: 255, g: 255, b: 255, match: match, threshold: match ? 25 : 200};
    };
    Page[name] = {
      name: name,
      colors: [
        white(135, 6, true), white(120, 6, false), white(135, -8, false),        // box, top left
        white(945, 306, true), white(960, 306, false), white(945, 324, false),   // box, bottom right
        white(210, 42, true), white(210, top === 802 ? 51 : 47, false), white(210, 58, true)  // the first ー of the title
      ],
      back: {x: 872, y: top + 270},
      next: {x: 872, y: top + 270},
      onDetect: switchToStartupMode
    };
  }
  rootWarning('RootDetectionBlueStacksAndroid13Jp', 802);
  rootWarning('RootDetectionBlueStacksAndroid9Jp', 822);
})();

// "Not enough coins" looks like NetworkTimeout to the script, whose retry button is where this one
// has "exchange for rubies". The script stops buying on the name OutOfMedals.
(function () {
  function face(match) {  // Chip's and Dale's foreheads, blue in the network error
    return [{x: 180, y: 900, r: 255, g: 243, b: 210, match: match, threshold: 60},
            {x: 890, y: 900, r: 255, g: 247, b: 214, match: match, threshold: 60}];
  }
  Page.OutOfCoins = {
    name: 'OutOfMedals',
    colors: Page.NetworkTimeout.colors.concat(face(true)),
    back: {x: 300, y: 1080},  // Cancel
    next: {x: 300, y: 1080}
  };
  Page.NetworkTimeout.colors = Page.NetworkTimeout.colors.concat(face(false));

  // The script looks for a red capsule machine; other machines have other colors.
  var capsule = Page.Confirm2025PurchaseCapsulePage;
  Page.ConfirmPurchaseAnyCapsulePage = {
    name: 'ConfirmPurchasePage',
    colors: capsule.colors.slice(0, 6).concat([  // the buttons
      {x: 740, y: 1680, r: 33, g: 197, b: 235, match: true, threshold: 30},  // left of the List button
      {x: 785, y: 1680, r: 240, g: 175, b: 8, match: true, threshold: 30},
      {x: 930, y: 1680, r: 240, g: 175, b: 8, match: true, threshold: 30}
    ]),
    back: capsule.back,
    next: capsule.next
  };

  // Ten boxes cover a spot that the script checks on the "TAP! OPEN!" screen.
  Page.TapOpenPageTenBoxes = {
    name: 'TapOpenPage',
    colors: Page.TapOpenPageCapsule.colors.filter(function (c) { return c.x !== 899; }),
    back: {x: 500, y: 1600},
    next: {x: 500, y: 1600}
  };
  // One Tsum of a 10x purchase, "Tap to next": like BoxPurchasedPage, without a close button.
  Page.TapToNextPage = {
    name: 'TapToNextPage',
    colors: [
      {x: 156, y: 1077, r: 33, g: 195, b: 231, match: true, threshold: 30},
      {x: 131, y: 1134, r: 33, g: 65, b: 107, match: true, threshold: 30},
      {x: 923, y: 1300, r: 33, g: 65, b: 107, match: true, threshold: 30},  // below the music badge
      {x: 904, y: 1396, r: 33, g: 199, b: 239, match: true, threshold: 30},
      {x: 389, y: 1634, r: 247, g: 174, b: 8, match: false, threshold: 100}
    ],
    back: {x: 500, y: 1600},
    next: {x: 500, y: 1600}
  };
})();

// A Tsum or ticket from the mailbox is shown on a page of its own. Its close button is lower than where the
// script taps, which then tried 100 times, lost 45 seconds and opened no other mail.
(function () {
  var RESULTS = ['BoxPurchasedPage', 'FriendInfo', 'ClosePage'];  // like in pull.js
  var upstreamTap = Tsum.prototype.tap;
  Tsum.prototype.tap = function (point, during) {
    if (point === Button.outReceiveClose) {
      var page = this.findPageObject(1, 200);
      if (page && RESULTS.indexOf(page.name) >= 0) point = page.next;
    }
    return upstreamTap.call(this, point, during);
  };
})();
