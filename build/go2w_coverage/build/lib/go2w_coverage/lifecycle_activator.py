"""Bring lifecycle nodes to ACTIVE, robust to lost service replies.

  ros2 run go2w_coverage lifecycle_activator /robot1/slam_toolbox [...]

Under heavy start-up load Fast DDS can drop a service reply. nav2's lifecycle
manager then waits forever (seen 2026-11-11: robot2 slam_toolbox configured, the
manager never heard back, robot2 had no map). Here every call has a timeout, and
before each new transition the node's real state is read again, so a transition
that happened but whose reply was lost is never repeated.
"""
import sys
import time

import rclpy
from lifecycle_msgs.msg import State, Transition
from lifecycle_msgs.srv import ChangeState, GetState
from rclpy.node import Node


class Activator(Node):
    def __init__(self):
        super().__init__('lifecycle_activator')

    def call(self, client, req, timeout):
        fut = client.call_async(req)
        rclpy.spin_until_future_complete(self, fut, timeout_sec=timeout)
        if not fut.done():
            client.remove_pending_request(fut)
            return None
        return fut.result()

    def activate(self, name):
        get = self.create_client(GetState, f'{name}/get_state')
        change = self.create_client(ChangeState, f'{name}/change_state')
        while not (get.wait_for_service(timeout_sec=5.0) and change.wait_for_service(timeout_sec=5.0)):
            self.get_logger().info(f'waiting for {name}')
        for _ in range(100):
            res = self.call(get, GetState.Request(), 5.0)
            if res is None:
                self.get_logger().warn(f'{name}: no reply to get_state, retrying')
                continue
            state = res.current_state.id
            if state == State.PRIMARY_STATE_ACTIVE:
                self.get_logger().info(f'{name} is active')
                return True
            if state == State.PRIMARY_STATE_UNCONFIGURED:
                tid = Transition.TRANSITION_CONFIGURE
            elif state == State.PRIMARY_STATE_INACTIVE:
                tid = Transition.TRANSITION_ACTIVATE
            elif state >= State.TRANSITION_STATE_CONFIGURING:
                continue   # a transition is running: ask again
            else:
                self.get_logger().error(f'{name}: unexpected state {res.current_state.label}')
                return False
            req = ChangeState.Request()
            req.transition.id = tid
            if self.call(change, req, 15.0) is None:
                self.get_logger().warn(f'{name}: no reply to transition {tid}, checking its state')
        self.get_logger().error(f'{name}: could not activate')
        return False


def main():
    """--keep: stay running and bring the nodes back to ACTIVE whenever they are not
    (e.g. after the coordinator's start-up watchdog restarted a stuck SLAM node)."""
    args = rclpy.utilities.remove_ros_args(sys.argv)[1:]
    keep = '--keep' in args
    names = [a for a in args if a != '--keep']
    rclpy.init()
    node = Activator()
    try:
        ok = all(node.activate(n) for n in names)
        while keep and rclpy.ok():
            time.sleep(3.0)
            for n in names:
                get = node.create_client(GetState, f'{n}/get_state')
                if not get.wait_for_service(timeout_sec=2.0):
                    continue
                res = node.call(get, GetState.Request(), 5.0)
                node.destroy_client(get)
                if res is not None and res.current_state.id != State.PRIMARY_STATE_ACTIVE:
                    node.get_logger().warn(f'{n} is {res.current_state.label}, activating it again')
                    node.activate(n)
    except KeyboardInterrupt:
        ok = True
    finally:
        node.destroy_node()
        rclpy.shutdown()
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
