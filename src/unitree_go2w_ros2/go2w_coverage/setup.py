from glob import glob
from setuptools import setup

package_name = 'go2w_coverage'

setup(
    name=package_name,
    version='0.1.0',
    packages=[package_name],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        ('share/' + package_name + '/launch', glob('launch/*.py')),
        ('share/' + package_name + '/rviz', glob('rviz/*.rviz')),
        ('share/' + package_name + '/config', glob('config/*.yaml') + glob('config/*.xml')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='sudhir',
    maintainer_email='sudhir@neuralroots.ai',
    description='On-demand online coverage path planning demo for one Go2-W',
    license='BSD',
    entry_points={
        'console_scripts': [
            'coverage_node = go2w_coverage.coverage_node:main',
            'grid_demo = go2w_coverage.grid_demo:main',
            'compare_runs = go2w_coverage.compare_runs:main',
            'benchmark = go2w_coverage.benchmark:main',
            'ondemcpp_demo = go2w_coverage.ondemcpp_demo:main',
            'multi_coverage_node = go2w_coverage.multi_coverage_node:main',
            'nav2_loader = go2w_coverage.nav2_loader:main',
            'lifecycle_activator = go2w_coverage.lifecycle_activator:main',
            'route_bench = go2w_coverage.route_bench:main',
            'paper_bench = go2w_coverage.paper_bench:main',
        ],
    },
)
