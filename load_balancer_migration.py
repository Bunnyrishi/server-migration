#!/usr/bin/env python3
"""
Load Balancer Migration Script
Migrates servers from old to new target groups with zero downtime
"""

import boto3
import time
import sys
from typing import List, Dict

class LoadBalancerMigration:
    def __init__(self, region: str = 'us-west-2'):
        """Initialize AWS clients"""
        self.elbv2_client = boto3.client('elbv2', region_name=region)
        self.ec2_client = boto3.client('ec2', region_name=region)
        
    def get_target_group_targets(self, target_group_arn: str) -> List[Dict]:
        """Get current targets in target group"""
        try:
            response = self.elbv2_client.describe_target_health(
                TargetGroupArn=target_group_arn
            )
            return response['TargetHealthDescriptions']
        except Exception as e:
            print(f"Error getting targets: {e}")
            return []
    
    def add_targets_to_group(self, target_group_arn: str, instance_ids: List[str], port: int = 80):
        """Add new servers to target group"""
        targets = [{'Id': instance_id, 'Port': port} for instance_id in instance_ids]
        
        try:
            self.elbv2_client.register_targets(
                TargetGroupArn=target_group_arn,
                Targets=targets
            )
            print(f"✅ Added {len(instance_ids)} new servers to target group")
            return True
        except Exception as e:
            print(f"❌ Error adding targets: {e}")
            return False
    
    def remove_targets_from_group(self, target_group_arn: str, instance_ids: List[str], port: int = 80):
        """Remove old servers from target group"""
        targets = [{'Id': instance_id, 'Port': port} for instance_id in instance_ids]
        
        try:
            self.elbv2_client.deregister_targets(
                TargetGroupArn=target_group_arn,
                Targets=targets
            )
            print(f"✅ Removed {len(instance_ids)} old servers from target group")
            return True
        except Exception as e:
            print(f"❌ Error removing targets: {e}")
            return False
    
    def wait_for_targets_healthy(self, target_group_arn: str, instance_ids: List[str], timeout: int = 300):
        """Wait for new targets to become healthy"""
        print("⏳ Waiting for new servers to become healthy...")
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            targets = self.get_target_group_targets(target_group_arn)
            healthy_targets = [
                target for target in targets 
                if target['Target']['Id'] in instance_ids and 
                target['TargetHealth']['State'] == 'healthy'
            ]
            
            if len(healthy_targets) == len(instance_ids):
                print("✅ All new servers are healthy!")
                return True
            
            print(f"⏳ {len(healthy_targets)}/{len(instance_ids)} servers healthy. Waiting...")
            time.sleep(10)
        
        print("❌ Timeout waiting for servers to become healthy")
        return False
    
    def migrate_servers(self, target_group_arn: str, old_instance_ids: List[str], 
                       new_instance_ids: List[str], port: int = 80):
        """
        Perform zero-downtime server migration
        1. Add new servers to target group
        2. Wait for new servers to become healthy
        3. Remove old servers from target group
        """
        print("🚀 Starting server migration...")
        print(f"Target Group: {target_group_arn}")
        print(f"Old Servers: {old_instance_ids}")
        print(f"New Servers: {new_instance_ids}")
        
        # Step 1: Add new servers
        if not self.add_targets_to_group(target_group_arn, new_instance_ids, port):
            return False
        
        # Step 2: Wait for new servers to be healthy
        if not self.wait_for_targets_healthy(target_group_arn, new_instance_ids):
            print("❌ New servers failed to become healthy. Rolling back...")
            self.remove_targets_from_group(target_group_arn, new_instance_ids, port)
            return False
        
        # Step 3: Remove old servers
        if not self.remove_targets_from_group(target_group_arn, old_instance_ids, port):
            print("⚠️ Warning: Failed to remove old servers. Manual cleanup required.")
            return False
        
        print("✅ Server migration completed successfully!")
        return True
    
    def rollback_migration(self, target_group_arn: str, old_instance_ids: List[str], 
                          new_instance_ids: List[str], port: int = 80):
        """Rollback migration by restoring old servers"""
        print("🔄 Rolling back migration...")
        
        # Remove new servers
        self.remove_targets_from_group(target_group_arn, new_instance_ids, port)
        
        # Add back old servers
        self.add_targets_to_group(target_group_arn, old_instance_ids, port)
        
        # Wait for old servers to be healthy
        if self.wait_for_targets_healthy(target_group_arn, old_instance_ids):
            print("✅ Rollback completed successfully!")
        else:
            print("❌ Rollback failed. Manual intervention required!")

def main():
    """Main migration script"""
    if len(sys.argv) < 4:
        print("Usage: python load_balancer_migration.py <target_group_arn> <old_instances> <new_instances>")
        print("Example: python load_balancer_migration.py arn:aws:elasticloadbalancing:us-west-2:123456789012:targetgroup/my-targets/50dc6c495c0c9188 i-old1,i-old2 i-new1,i-new2")
        sys.exit(1)
    
    target_group_arn = sys.argv[1]
    old_instances = sys.argv[2].split(',')
    new_instances = sys.argv[3].split(',')
    
    # Initialize migration
    migration = LoadBalancerMigration()
    
    try:
        # Perform migration
        success = migration.migrate_servers(
            target_group_arn=target_group_arn,
            old_instance_ids=old_instances,
            new_instance_ids=new_instances
        )
        
        if not success:
            print("❌ Migration failed!")
            sys.exit(1)
            
    except KeyboardInterrupt:
        print("\n🛑 Migration interrupted. Starting rollback...")
        migration.rollback_migration(target_group_arn, old_instances, new_instances)
        sys.exit(1)
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        print("🔄 Starting rollback...")
        migration.rollback_migration(target_group_arn, old_instances, new_instances)
        sys.exit(1)

if __name__ == "__main__":
    main()