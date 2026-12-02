"""Load one robot's Nav2 servers into its component container, with retries.

Replaces LoadComposableNodes from nav2 navigation_launch.py. Under heavy start-up
load Fast DDS can drop a load_node reply ("failed to send response ... timeout");
launch then waits forever and that robot's Nav2 never comes up. Here every call has
a timeout, and before a retry the container is asked which nodes it already has, so
no node is loaded twice.

Components do not read the container's --params-file, so each node's parameters
are read from the robot's Nav2 yaml and sent with its load_node request.
"""
import sys
import time

import yaml
from lifecycle_msgs.msg import State
from lifecycle_msgs.srv import GetState
from rclpy.parameter import Parameter as RclpyParameter

import rclpy
from composition_interfaces.srv import ListNodes, LoadNode
from rcl_interfaces.msg import Parameter, ParameterType, ParameterValue
from rclpy.node import Node

from go2w_coverage.lifecycle_activator import Activator

# (package, plugin, name, extra remaps) in navigation_launch.py order
NODES = [
    ('nav2_controller', 'nav2_controller::ControllerServer', 'controller_server', [('cmd_vel', 'cmd_vel_nav')]),
    ('nav2_smoother', 'nav2_smoother::SmootherServer', 'smoother_server', []),
    ('nav2_planner', 'nav2_planner::PlannerServer', 'planner_server', []),
    ('nav2_route', 'nav2_route::RouteServer', 'route_server', []),
    ('nav2_behaviors', 'behavior_server::BehaviorServer', 'behavior_server', [('cmd_vel', 'cmd_vel_nav')]),
    ('nav2_bt_navigator', 'nav2_bt_navigator::BtNavigator', 'bt_navigator', []),
    ('nav2_waypoint_follower', 'nav2_waypoint_follower::WaypointFollower', 'waypoint_follower', []),
    ('nav2_velocity_smoother', 'nav2_velocity_smoother::VelocitySmoother', 'velocity_smoother',
     [('cmd_vel', 'cmd_vel_nav')]),
    ('nav2_collision_monitor', 'nav2_collision_monitor::CollisionMonitor', 'collision_monitor', []),
    ('opennav_docking', 'opennav_docking::DockingServer', 'docking_server', []),
]
LIFECYCLE_NODES = ['controller_server', 'smoother_server', 'planner_server', 'route_server',
                   'behavior_server', 'velocity_smoother', 'collision_monitor', 'bt_navigator',
                   'waypoint_follower', 'docking_server']


def flatten(d, prefix=''):
    for k, v in d.items():
        key = f'{prefix}{k}'
        if isinstance(v, dict):
            yield from flatten(v, key + '.')
        else:
            yield key, v


def yaml_params(params_file, node):
    """Parameter messages for one node from a {node: {ros__parameters: ...}} yaml."""
    with open(params_file) as f:
        data = yaml.safe_load(f) or {}
    out = []
    for key, v in flatten(data.get(node, {}).get('ros__parameters', {})):
        if isinstance(v, list):
            if not v:
                continue   # type of an empty list is unknown: keep the node default
            if all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v) \
                    and any(isinstance(x, float) for x in v):
                v = [float(x) for x in v]
        out.append(RclpyParameter(key, value=v).to_parameter_msg())
    return out


def param(name, value):
    v = ParameterValue()
    if isinstance(value, bool):
        v.type, v.bool_value = ParameterType.PARAMETER_BOOL, value
    else:
        v.type, v.string_array_value = ParameterType.PARAMETER_STRING_ARRAY, list(value)
    return Parameter(name=name, value=v)


class Loader(Node):
    def __init__(self, ns, params_file):
        super().__init__('nav2_loader', namespace=ns)
        self.ns = ns
        self.params_file = params_file
        container = f'/{ns}/nav2_container/_container'
        self.load = self.create_client(LoadNode, f'{container}/load_node')
        self.list = self.create_client(ListNodes, f'{container}/list_nodes')

    def call(self, client, req, timeout):
        fut = client.call_async(req)
        rclpy.spin_until_future_complete(self, fut, timeout_sec=timeout)
        if not fut.done():
            client.remove_pending_request(fut)
            return None
        return fut.result()

    def loaded(self):
        res = self.call(self.list, ListNodes.Request(), 10.0)
        return None if res is None else set(res.full_node_names)

    def run(self):
        while not (self.load.wait_for_service(timeout_sec=5.0) and self.list.wait_for_service(timeout_sec=5.0)):
            self.get_logger().info('waiting for the Nav2 container')
        todo = [(p, pl, n, [('/tf', 'tf'), ('/tf_static', 'tf_static')] + r, yaml_params(self.params_file, n))
                for p, pl, n, r in NODES]
        todo.append(('nav2_lifecycle_manager', 'nav2_lifecycle_manager::LifecycleManager',
                     'lifecycle_manager_navigation', [],
                     [param('autostart', True), param('node_names', LIFECYCLE_NODES)]))
        for package, plugin, name, remaps, params in todo:
            full = f'/{self.ns}/{name}'
            for attempt in range(1, 11):
                have = self.loaded()
                if have is not None and full in have:
                    break
                req = LoadNode.Request(package_name=package, plugin_name=plugin, node_name=name,
                                       node_namespace=f'/{self.ns}',
                                       remap_rules=[f'{a}:={b}' for a, b in remaps],
                                       parameters=params + [param('use_sim_time', True)])
                res = self.call(self.load, req, 30.0)
                if res is not None and res.success:
                    break
                why = 'no reply' if res is None else res.error_message
                self.get_logger().warn(f'loading {name} failed (attempt {attempt}: {why}), retrying')
            else:
                self.get_logger().error(f'could not load {name}')
                return 1
        self.get_logger().info('all Nav2 servers loaded')
        return self.ensure_active()

    def ensure_active(self):
        """The lifecycle manager can hang on a lost reply too: if Nav2 is not active
        after 60 s, bring the servers up one by one with state-checked retries."""
        get = self.create_client(GetState, f'/{self.ns}/bt_navigator/get_state')
        deadline = time.time() + 60.0
        while time.time() < deadline:
            if get.wait_for_service(timeout_sec=2.0):
                res = self.call(get, GetState.Request(), 5.0)
                if res is not None and res.current_state.id == State.PRIMARY_STATE_ACTIVE:
                    self.get_logger().info('Nav2 is active')
                    return 0
            time.sleep(2.0)
        self.get_logger().warn('Nav2 not active after 60 s, activating the servers directly')
        act = Activator()
        try:
            ok = all(act.activate(f'/{self.ns}/{n}') for n in LIFECYCLE_NODES)
        finally:
            act.destroy_node()
        return 0 if ok else 1


def main():
    args = rclpy.utilities.remove_ros_args(sys.argv)
    rclpy.init()
    node = Loader(args[1], args[2])
    try:
        code = node.run()
    finally:
        node.destroy_node()
        rclpy.shutdown()
    sys.exit(code)


if __name__ == '__main__':
    main()
