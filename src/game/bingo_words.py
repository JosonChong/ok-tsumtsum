"""What a mission of the table bingo_cards.json is about, in words. They are translated in i18n/texts.json."""

GOALS = {'tsums': 'Clear Tsums', 'my_tsums': 'Clear your own Tsum', 'big_tsums': 'Clear big Tsums', 'score': 'Score',
         'coins': 'Coins', 'exp': 'Exp', 'fever': 'Fevers', 'skills': 'Skills', 'chain': 'Long chain', 'combo': 'Combo',
         'bombs': 'Bubbles of any kind', 'score_bombs': 'Score bubbles', 'coin_bombs': 'Coin bubbles',
         'time_bombs': 'Time bubbles', 'star_bombs': 'Star bubbles', 'exp_bombs': 'Exp bubbles',
         'plays': 'Rounds played', 'coins_exact': 'Exactly this many coins',
         'coins_end': 'Last digits of the coins', 'score_end': 'Last digit of the score', 'other': 'Something special'}
SCOPES = {'one_play': 'in one round', 'total': 'in total'}
CONDITIONS = {
    'black': 'black', 'blue': 'blue', 'brown': 'brown', 'green': 'green', 'purple': 'purple', 'red': 'red',
    'white': 'white', 'yellow': 'yellow', 'boy': 'boys', 'girl': 'girls', 'prince': 'princes', 'princess': 'princesses',
    'villain': 'villains', 'cat': 'cats', 'dog': 'dogs', 'rabbit': 'rabbits', 'sea': 'from the sea',
    'mouth': 'visible mouth', 'beak': 'beak', 'beard': 'beard', 'cheeks': 'red cheeks', 'eyebrows': 'eyebrows',
    'eyelashes': 'eyelashes', 'eyes_white': 'white in the eyes', 'ears_droopy': 'droopy ears', 'ears_pink': 'pink ears',
    'ears_pointy': 'pointed ears', 'ears_round': 'round ears', 'nose_black': 'black nose', 'nose_pink': 'pink nose',
    'nose_triangle': 'triangular nose', 'hands_black': 'black hands', 'hands_white': 'white hands',
    'hands_yellow': 'yellow hands', 'hair_three': 'three hairs', 'hair_tied': 'tied hair', 'hair_tuft': 'tuft of hair',
    'hair_white': 'white hair', 'horns': 'horns', 'fins': 'fins', 'tail': 'tail', 'collar': 'collar', 'crown': 'crown',
    'flower': 'flower', 'hat': 'hat', 'ribbon': 'ribbon', 'happiness': 'Happiness Box', 'premium': 'Premium Box',
    'plus': 'Tsum Plus', 'halloween': 'Halloween', 'alien': 'three-eyed alien', 'donald': 'Donald', 'goofy': 'Goofy',
    'mickey': 'Mickey', 'minnie': 'Minnie', 'pixar': 'Pixar',
    **{f'letter_{letter.lower()}': f'initial {letter}' for letter in 'ABDJMNPST'},
    'series_aladdin': 'Aladdin', 'series_alice': 'Alice in Wonderland', 'series_bambi': 'Bambi',
    'series_beauty': 'Beauty and the Beast', 'series_chip': 'Chip and Dale', 'series_frozen': 'Frozen',
    'series_lilo': 'Lilo & Stitch', 'series_lion': 'The Lion King', 'series_mermaid': 'The Little Mermaid',
    'series_mickey': 'Mickey & Friends', 'series_monsters': 'Monsters, Inc.', 'series_peter': 'Peter Pan',
    'series_pinocchio': 'Pinocchio', 'series_pooh': 'Winnie the Pooh', 'series_sleeping': 'Sleeping Beauty',
    'series_starwars': 'Star Wars', 'series_tangled': 'Tangled', 'series_toy': 'Toy Story', 'series_zootopia': 'Zootopia',
    'skill_bubble': 'skill makes bubbles', 'skill_burst': 'skill clears Tsums', 'skill_center': 'skill clears the middle',
    'skill_diagonal': 'skill clears diagonally', 'skill_friend': 'skill calls a friend', 'skill_heart': 'skill shows hearts',
    'skill_horizontal': 'skill clears a horizontal line', 'skill_lover': 'skill calls a sweetheart',
    'skill_random': 'skill clears at random', 'skill_tail': 'skill wags the tail', 'skill_time': 'skill stops the time',
    'skill_vertical': 'skill clears a vertical line'}

PRIZES = 'Oswald', 'Alien', 'Olaf', 'Tiana', 'R2-D2'  # the Tsums some cards give


def describe(goal, scope, condition, tr=str):
    words = f'{tr(GOALS[goal])}, {tr(SCOPES[scope])}'
    return f'{words}: {tr(CONDITIONS[condition])}' if condition else words
