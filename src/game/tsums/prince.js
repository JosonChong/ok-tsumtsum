// Prince 王子: his skill turns more than 20 others into Snow Whites. They can be linked together with him, see
// prince_friends.png. For missions with a long chain the Princes are saved up and the skill comes last.
(function () {
playBetter.tsums.prince = {
  skillType: 'burst',
  ownFirst: true,
  mash: playBetter.BURST.mash,
  glow: 'prince',
  change: 20
};
})();
