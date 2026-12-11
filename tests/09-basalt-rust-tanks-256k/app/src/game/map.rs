//! Map grid, tile types, and the five hand-designed stages.
//!
//! Maps use a compact ASCII format (one char per tile):
//!
//! ```text
//! .  empty          #  brick (2 hits, shows a crack after 1)
//! =  steel          ~  water (blocks tanks, bullets fly over)
//! *  bush (walkable, hides tanks)
//! _  ice (tanks slide for 1-2 extra steps)
//! B  base (eagle)   P  player spawn   S  enemy spawn (exactly 3, top rows)
//! ```

use crate::game::types::Pos;

pub const MAP_W: u32 = 26;
pub const MAP_H: u32 = 26;

/// One tile of the battlefield.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Tile {
    Empty,
    /// Destructible brick; `2` = intact, `1` = cracked.
    Brick(u8),
    /// Indestructible by normal bullets; only gun level 3 pierces it.
    Steel,
    /// Blocks tanks, bullets fly over.
    Water,
    /// Walkable, visually hides tanks.
    Bush,
    /// Tanks slide for 1-2 extra steps here.
    Ice,
    /// The eagle. Any bullet hit destroys it and ends the game.
    Base,
}

impl Tile {
    pub fn blocks_tanks(self) -> bool {
        matches!(
            self,
            Tile::Brick(_) | Tile::Steel | Tile::Water | Tile::Base
        )
    }

    pub fn is_bush(self) -> bool {
        self == Tile::Bush
    }

    pub fn is_ice(self) -> bool {
        self == Tile::Ice
    }
}

/// Parsed and validated battlefield.
#[derive(Debug, Clone)]
pub struct GameMap {
    pub w: u32,
    pub h: u32,
    tiles: Vec<Tile>,
    pub base_pos: Pos,
    pub player_spawns: Vec<Pos>,
    pub enemy_spawns: [Pos; 3],
}

/// Errors produced while parsing/validating a map.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum MapError {
    WrongSize { got: usize, expected: usize },
    BadRowLength { row: usize, len: usize },
    UnknownChar { row: usize, col: usize, ch: char },
    MissingBase,
    TooManyBases,
    MissingPlayerSpawn,
    WrongEnemySpawns { got: usize },
    EnemySpawnNotTop { x: u32, y: u32 },
}

impl std::fmt::Display for MapError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            MapError::WrongSize { got, expected } => {
                write!(f, "map has {got} rows, expected {expected}")
            }
            MapError::BadRowLength { row, len } => {
                write!(f, "row {row} has {len} chars, expected {MAP_W}")
            }
            MapError::UnknownChar { row, col, ch } => {
                write!(f, "row {row} col {col}: unknown tile char {ch:?}")
            }
            MapError::MissingBase => write!(f, "map has no base (B)"),
            MapError::TooManyBases => write!(f, "map has more than one base (B)"),
            MapError::MissingPlayerSpawn => write!(f, "map has no player spawn (P)"),
            MapError::WrongEnemySpawns { got } => {
                write!(f, "map has {got} enemy spawns (S), expected 3")
            }
            MapError::EnemySpawnNotTop { x, y } => {
                write!(f, "enemy spawn at ({x}, {y}) is not in the top rows")
            }
        }
    }
}

impl std::error::Error for MapError {}

fn parse_tile(ch: char) -> Option<Tile> {
    match ch {
        '.' => Some(Tile::Empty),
        '#' => Some(Tile::Brick(2)),
        '=' => Some(Tile::Steel),
        '~' => Some(Tile::Water),
        '*' => Some(Tile::Bush),
        '_' => Some(Tile::Ice),
        'B' => Some(Tile::Base),
        // Spawn markers become empty ground after validation.
        'P' | 'S' => Some(Tile::Empty),
        _ => None,
    }
}

impl GameMap {
    /// Parse an ASCII map, validating structure and markers.
    pub fn from_ascii(src: &str) -> Result<GameMap, MapError> {
        let rows: Vec<&str> = src.trim_end_matches('\n').split('\n').collect();
        if rows.len() != MAP_H as usize {
            return Err(MapError::WrongSize {
                got: rows.len(),
                expected: MAP_H as usize,
            });
        }
        let mut tiles = Vec::with_capacity((MAP_W * MAP_H) as usize);
        let mut base_pos = None;
        let mut player_spawns = Vec::new();
        let mut enemy_spawns = [None, None, None];
        let mut enemy_count = 0;

        for (y, row) in rows.iter().enumerate() {
            if row.len() != MAP_W as usize {
                return Err(MapError::BadRowLength {
                    row: y,
                    len: row.len(),
                });
            }
            for (x, ch) in row.chars().enumerate() {
                let tile = parse_tile(ch).ok_or(MapError::UnknownChar { row: y, col: x, ch })?;
                let pos = Pos::new(x as u32, y as u32);
                match ch {
                    'B' => {
                        if base_pos.is_some() {
                            return Err(MapError::TooManyBases);
                        }
                        base_pos = Some(pos);
                    }
                    'P' => player_spawns.push(pos),
                    'S' => {
                        if y > 1 {
                            return Err(MapError::EnemySpawnNotTop {
                                x: x as u32,
                                y: y as u32,
                            });
                        }
                        enemy_spawns[enemy_count.min(2)] = Some(pos);
                        enemy_count += 1;
                    }
                    _ => {}
                }
                tiles.push(tile);
            }
        }

        let base_pos = base_pos.ok_or(MapError::MissingBase)?;
        if player_spawns.is_empty() {
            return Err(MapError::MissingPlayerSpawn);
        }
        if enemy_count != 3 || enemy_spawns.iter().any(Option::is_none) {
            return Err(MapError::WrongEnemySpawns { got: enemy_count });
        }

        Ok(GameMap {
            w: MAP_W,
            h: MAP_H,
            tiles,
            base_pos,
            player_spawns,
            enemy_spawns: [
                enemy_spawns[0].unwrap_or(Pos::new(0, 0)),
                enemy_spawns[1].unwrap_or(Pos::new(12, 0)),
                enemy_spawns[2].unwrap_or(Pos::new(25, 0)),
            ],
        })
    }

    pub fn tile(&self, pos: Pos) -> Tile {
        self.tiles[(pos.y * self.w + pos.x) as usize]
    }

    pub fn in_bounds(&self, pos: Pos) -> bool {
        pos.x < self.w && pos.y < self.h
    }

    pub fn set_tile(&mut self, pos: Pos, tile: Tile) {
        if self.in_bounds(pos) {
            self.tiles[(pos.y * self.w + pos.x) as usize] = tile;
        }
    }

    /// Tile under a position, or None when out of bounds.
    pub fn tile_at(&self, pos: Pos) -> Option<Tile> {
        if self.in_bounds(pos) {
            Some(self.tile(pos))
        } else {
            None
        }
    }

    pub fn base_neighbors(&self) -> Vec<Pos> {
        let b = self.base_pos;
        [(-1, 0), (1, 0), (0, -1), (0, 1)]
            .iter()
            .filter_map(|(dx, dy)| b.offset(*dx, *dy))
            .filter(|p| self.in_bounds(*p))
            .collect()
    }

    /// A minimal valid battlefield, used as a panic-free fallback if a
    /// built-in stage map ever fails to parse.
    pub fn minimal() -> GameMap {
        let mut tiles = vec![Tile::Empty; (MAP_W * MAP_H) as usize];
        let idx = |x: u32, y: u32| (y * MAP_W + x) as usize;
        for (x, y) in [(11, 24), (12, 24), (13, 24), (11, 25), (13, 25)] {
            tiles[idx(x, y)] = Tile::Brick(2);
        }
        tiles[idx(12, 25)] = Tile::Base;
        GameMap {
            w: MAP_W,
            h: MAP_H,
            tiles,
            base_pos: Pos::new(12, 25),
            player_spawns: vec![Pos::new(7, 25), Pos::new(18, 25)],
            enemy_spawns: [Pos::new(0, 0), Pos::new(12, 0), Pos::new(25, 0)],
        }
    }
}

/// The five stages, in order. Each is exactly 26x26.
pub const STAGE_MAPS: [&str; 5] = [STAGE_1, STAGE_2, STAGE_3, STAGE_4, STAGE_5];

pub fn stage_map(stage: u32) -> Option<&'static str> {
    STAGE_MAPS
        .get(stage.saturating_sub(1).min(4) as usize)
        .copied()
}

const STAGE_1: &str = "\
S...........S............S
..........................
..........................
..........................
..#######........#######..
..........................
......#.....==.....#......
......#............#......
......#.*........*.#......
......#...######...#......
......#...######...#......
......#...######...#......
......#............#......
..........................
..........................
..###................###..
..###......####......###..
..###......####......###..
..........................
..........................
...**................**...
............**............
..........................
..........................
...........###............
.......P...#B#....P.......
";

const STAGE_2: &str = "\
S...........S............S
..........................
..*....................*..
..........................
..........................
...........####...........
....#......####......#....
....#......####......#....
....#................#....
....#.......__.......#....
....#................#....
..........................
~~~~~~~~~~......~~~~~~~~~~
~~~~~~~~~~......~~~~~~~~~~
..........................
..........................
........###....###........
..........................
..........................
.....___....==....___.....
.....___....==....___.....
.....___....==....___.....
..*.........==.........*..
..........................
...........###............
.......P...#B#....P.......
";

const STAGE_3: &str = "\
S...........S............S
..........................
..........................
...==.......==.......==...
...==.......==.......==...
..........................
..........................
..*....##........##....*..
.......##...##...##.......
............##............
............##............
...########....########...
..........................
..........................
...........____...........
.....__............__.....
.....__............__.....
.....__............__.....
.....__............__.....
.....__.==========.__.....
..........................
............##............
............##............
..........................
...........###............
.......P...#B#....P.......
";

const STAGE_4: &str = "\
S...........S............S
..........................
..........................
..........................
......####......####......
......####..__..####......
..........................
..........................
~~~........====........~~~
~~~........====........~~~
~~~..#..............#..~~~
~~~..#..............#..~~~
~~~..#..............#..~~~
~~~..#..##########..#..~~~
~~~..#..............#..~~~
~~~..#..............#..~~~
~~~........****........~~~
~~~........****........~~~
..........................
...****............****...
...****............****...
.........********.........
.........********.........
..........................
...........###............
.......P...#B#....P.......
";

const STAGE_5: &str = "\
S...........S............S
..........................
..........................
.........*......*.........
..##..................##..
..##..................##..
..##.......####.......##..
..##.......####.......##..
..##.......####.......##..
......==..........==......
......==..........==......
......==....__....==......
............__............
..........................
....##################....
....#................#....
....#................#....
....#................#....
........===....===........
........=........=........
........=........=........
.....__.=........=.__.....
.....__.=*......*=.__.....
.....__.=........=.__.....
...........###............
.......P...#B#....P.......
";

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_five_stages_parse_and_validate() {
        for (i, src) in STAGE_MAPS.iter().enumerate() {
            let map =
                GameMap::from_ascii(src).unwrap_or_else(|e| panic!("stage {} failed: {e}", i + 1));
            assert_eq!(map.w, MAP_W);
            assert_eq!(map.h, MAP_H);
            assert!(!map.player_spawns.is_empty());
            // Base sits at the bottom center area.
            assert!(
                map.base_pos.y >= MAP_H - 2,
                "base too high on stage {}",
                i + 1
            );
            let cx = MAP_W / 2;
            assert!(
                map.base_pos.x >= cx.saturating_sub(2) && map.base_pos.x <= cx + 2,
                "base not centered on stage {}",
                i + 1
            );
        }
    }

    #[test]
    fn rejects_bad_maps() {
        assert!(matches!(
            GameMap::from_ascii("too short"),
            Err(MapError::WrongSize { .. })
        ));
        let mut bad = String::new();
        for y in 0..MAP_H {
            let mut row = ".".repeat(MAP_W as usize);
            if y == 0 {
                row = "S".repeat(MAP_W as usize);
            }
            bad.push_str(&row);
            bad.push('\n');
        }
        // No base, no player spawn.
        assert!(matches!(
            GameMap::from_ascii(&bad),
            Err(MapError::MissingBase)
        ));
        // Two bases.
        let two_bases = bad.replace('S', "B").replace('.', "#");
        assert!(matches!(
            GameMap::from_ascii(&two_bases),
            Err(MapError::TooManyBases)
        ));
    }

    #[test]
    fn rejects_enemy_spawn_in_middle() {
        let mut rows: Vec<String> = vec![".".repeat(MAP_W as usize); MAP_H as usize];
        let set = |row: &mut String, x: usize, ch: char| {
            let mut chars: Vec<char> = row.chars().collect();
            chars[x] = ch;
            *row = chars.into_iter().collect();
        };
        set(&mut rows[0], 0, 'S');
        set(&mut rows[13], 12, 'S');
        set(&mut rows[25], 7, 'P');
        set(&mut rows[25], 12, 'B');
        let src = rows.join("\n") + "\n";
        assert!(matches!(
            GameMap::from_ascii(&src),
            Err(MapError::EnemySpawnNotTop { .. })
        ));
    }

    #[test]
    fn tile_semantics() {
        assert!(Tile::Water.blocks_tanks());
        assert!(!Tile::Bush.blocks_tanks());
        assert!(!Tile::Ice.blocks_tanks());
        assert!(Tile::Brick(1).blocks_tanks());
        assert!(Tile::Bush.is_bush());
        assert!(Tile::Ice.is_ice());
    }

    #[test]
    fn stage_lookup_clamps_into_range() {
        assert!(stage_map(1).is_some());
        assert!(stage_map(5).is_some());
        assert_eq!(stage_map(5), stage_map(9));
        assert_ne!(stage_map(1), stage_map(9));
    }
}
