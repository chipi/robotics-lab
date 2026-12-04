//! robotd's contact odometry (Pollen's `odometry` crate, unchanged) over angles logged by odom_play_slip.py: the first line
//! names the angles' joints, each line after is `sim_time qw qx qy qz angle...`. Prints `sim_time x y yaw` per sample.
use duck_ipc_proto::JOINT_NAMES;
use std::io::{BufRead, BufReader};

fn main() {
    let path = std::env::args().nth(1).expect("a servo.txt or link.txt");
    let mut lines = BufReader::new(std::fs::File::open(path).expect("readable")).lines();
    let header = lines.next().expect("a header").expect("text");
    let slot: Vec<Option<usize>> = header.split_whitespace().map(|n| JOINT_NAMES.iter().position(|j| *j == n)).collect();
    let mut odo = odometry::Odometry::alpha();
    for line in lines {
        let v: Vec<f64> = line.expect("text").split_whitespace().map(|x| x.parse().expect("a number")).collect();
        let mut joints = [0.0; JOINT_NAMES.len()];
        for (k, s) in slot.iter().enumerate() {
            if let Some(i) = s {
                joints[*i] = v[5 + k];
            }
        }
        odo.update(&joints, [v[1], v[2], v[3], v[4]]);
        let p = odo.position();
        println!("{} {} {} {}", v[0], p[0], p[1], odo.yaw());
    }
}
