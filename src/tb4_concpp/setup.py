from glob import glob

from setuptools import setup

package_name = 'tb4_concpp'

setup(
    name=package_name,
    version='0.1.0',
    packages=[package_name],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml', 'README.md']),
        ('share/' + package_name + '/launch', glob('launch/*.launch.py')),
        ('share/' + package_name + '/config', glob('config/*.yaml') + glob('config/*.xml')),
        ('share/' + package_name + '/scripts', glob('scripts/*.sh')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    description='10 TurtleBot 4 robots, ConCPP online multi-robot coverage (Gazebo + SLAM + Nav2)',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'multi_coverage_node = tb4_concpp.multi_coverage_node:main',
            'nav2_loader = tb4_concpp.nav2_loader:main',
            'lifecycle_activator = tb4_concpp.lifecycle_activator:main',
            'twist_to_stamped = tb4_concpp.twist_to_stamped:main',
        ],
    },
)
