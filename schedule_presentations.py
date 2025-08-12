#!/usr/bin/env python3
"""
Presentation Scheduler
Schedules student presentations based on availability and constraints
"""

import pandas as pd
from datetime import datetime
from collections import defaultdict
import json
import os
import random

# ===== CONFIGURATION VARIABLES =====
# Adjust these as needed

# Scheduling parameters
MAX_PER_SLOT = 14  # Maximum presenters per time slot (increased to avoid after 3:30)
MIN_BUFFER_SIZE = 12  # Fill slots to this level before moving to next slot
MINUTES_PER_PERSON = 5  # Minutes allocated per presenter

# Time slots configuration
# Format: (day, time, slot_duration_minutes)
TIME_SLOTS = [
    ("Thursday, Aug 7", "10:00am-11:30am", 90),
    ("Thursday, Aug 7", "11:30am-1pm", 90),
    ("Thursday, Aug 7", "1:00pm-3:30pm", 150),
    ("Thursday, Aug 7", "After 3:30pm", 120),
    ("Friday, Aug 8", "10:00am-11:30am", 90),
    ("Friday, Aug 8", "11:30am-1pm", 90),
    ("Friday, Aug 8", "1:00pm-3:30pm", 150),
    ("Friday, Aug 8", "After 3:30pm", 120),
]

# Slot allocation strategy - removed, we now allow mixed sessions

# File paths
INPUT_CSV = "Final week! (Responses) - Form Responses 1.csv"
OUTPUT_SCHEDULE = "output/final_schedule.csv"
OUTPUT_MARKDOWN = "output/presentation_schedule.md"

# ===== MAIN SCHEDULING LOGIC =====

class PresentationScheduler:
    def __init__(self):
        self.slots = self._initialize_slots()
        self.assignments = []
        self.unscheduled = []
        
    def _initialize_slots(self):
        """Initialize time slots with metadata"""
        slots = []
        for day, time, duration in TIME_SLOTS:
            slots.append({
                "day": day,
                "time": time,
                "duration": duration,
                "capacity": min(MAX_PER_SLOT, duration // MINUTES_PER_PERSON),
                "assigned": [],
                "count": 0
            })
        return slots
    
    def load_data(self, filepath):
        """Load and clean the CSV data"""
        df = pd.read_csv(filepath)
        
        # Clean column names
        df.columns = df.columns.str.strip()
        
        # Filter for presenters only (exclude "No, I'll do it... sometime later")
        print(f"Unique presentation values: {df['I will be presenting a project'].unique()}")
        presenters = df[df['I will be presenting a project'].isin(['Yes!!!', 'Yes, if I have to :('])].copy()
        
        # Track those who said no
        no_presenters = df[df['I will be presenting a project'] == "No, I'll do it... sometime later"]
        if len(no_presenters) > 0:
            print(f"\nExcluding {len(no_presenters)} people who will present later:")
            for _, person in no_presenters.iterrows():
                print(f"  - {person['Your name']}")
        
        # Handle duplicates - keep last entry
        presenters = presenters.drop_duplicates(subset=['Your name'], keep='last')
        
        # Clean up data
        presenters['name'] = presenters['Your name'].fillna('').str.strip()
        presenters['mode'] = presenters['I will be presenting...'].fillna('').str.strip()
        presenters['enthusiasm'] = presenters['I will be presenting a project']
        
        # Parse availability
        presenters['thursday_slots'] = presenters['I can present at... [Thursday, Aug 7]'].fillna('').str.split(', ')
        presenters['friday_slots'] = presenters['I can present at... [Friday, Aug 8]'].fillna('').str.split(', ')
        
        # Clean empty strings from slot lists
        presenters['thursday_slots'] = presenters['thursday_slots'].apply(lambda x: [s for s in x if s])
        presenters['friday_slots'] = presenters['friday_slots'].apply(lambda x: [s for s in x if s])
        
        return presenters
    
    def _get_presenter_priority(self, presenter):
        """Calculate priority score (lower = higher priority)"""
        total_slots = len(presenter['thursday_slots']) + len(presenter['friday_slots'])
        
        # Priority factors
        priority = 0
        
        # 1. Fewer available slots = higher priority
        if total_slots == 0:
            return float('inf')  # Cannot be scheduled
        elif total_slots == 1:
            priority = 0
        elif total_slots <= 3:
            priority = 1
        else:
            priority = 2
            
        # 2. Less enthusiastic presenters get slight priority to ensure they're included
        if presenter['enthusiasm'] == 'Yes, if I have to :(':
            priority -= 0.5
            
        # 3. Special priority for remote presenters who can ONLY do Friday 1:00pm-3:30pm
        if (presenter['mode'] == 'Remotely' and 
            len(presenter['friday_slots']) == 1 and
            '1:00pm-3:30pm' in presenter['friday_slots']):
            priority = -1  # Highest priority
            
        return float(priority)  # Ensure it's always a float
    
    def _is_slot_available(self, slot, presenter):
        """Check if presenter is available for a given slot"""
        if slot['day'] == "Thursday, Aug 7":
            return slot['time'] in presenter['thursday_slots']
        else:
            return slot['time'] in presenter['friday_slots']
    
    def _should_use_slot(self, slot, presenter, is_only_option=False):
        """Check if we should use this slot"""
        # Rule 1: Never use After 3:30pm unless it's the only option
        if slot['time'] == "After 3:30pm" and not is_only_option:
            return False
                
        # Rule 2: Don't exceed capacity
        if slot['count'] >= slot['capacity']:
            return False
            
        return True
    
    def _get_slot_priority(self, slot):
        """Simple priority ordering for slots"""
        # Priority order: Thursday before Friday, earlier times first, avoid After 3:30pm
        day_priority = 0 if slot['day'] == "Thursday, Aug 7" else 1
        time_priority = {
            "10:00am-11:30am": 0,
            "11:30am-1pm": 1,
            "1:00pm-3:30pm": 2,
            "After 3:30pm": 99  # Last resort
        }
        return (day_priority, time_priority.get(slot['time'], 99))
    
    def schedule_presenters(self, presenters_df):
        """Main scheduling algorithm"""
        # Convert to list
        presenters_list = presenters_df.to_dict('records')
        
        # Separate unschedulable presenters
        schedulable = [p for p in presenters_list if self._get_presenter_priority(p) != float('inf')]
        unschedulable = [p for p in presenters_list if self._get_presenter_priority(p) == float('inf')]
        
        # Group by priority
        priority_groups = defaultdict(list)
        for presenter in schedulable:
            priority = self._get_presenter_priority(presenter)
            priority_groups[priority].append(presenter)
        
        # Shuffle within each priority group
        for priority in priority_groups:
            random.shuffle(priority_groups[priority])
        
        # Rebuild schedulable list maintaining priority order but randomized within groups
        schedulable = []
        for priority in sorted(priority_groups.keys()):
            schedulable.extend(priority_groups[priority])
        
        # Add unschedulable presenters directly to unscheduled list
        for presenter in unschedulable:
            self.unscheduled.append({
                'name': presenter['name'],
                'mode': presenter['mode'],
                'available_thursday': ', '.join(presenter['thursday_slots']),
                'available_friday': ', '.join(presenter['friday_slots'])
            })
        
        # Schedule each presenter
        for presenter in schedulable:
            scheduled = False
            
            # Find all available slots for this presenter
            available_slots = []
            for i, slot in enumerate(self.slots):
                if self._is_slot_available(slot, presenter):
                    # Check if this slot passes our rules
                    if self._should_use_slot(slot, presenter, is_only_option=False):
                        available_slots.append(i)
            
            # If still no slots, allow After 3:30pm
            if not available_slots:
                for i, slot in enumerate(self.slots):
                    if self._is_slot_available(slot, presenter):
                        if self._should_use_slot(slot, presenter, is_only_option=True):
                            available_slots.append(i)
            
            # Sort available slots by priority (Thursday first, earlier times first)
            available_slots.sort(key=lambda i: self._get_slot_priority(self.slots[i]))
            
            # Fill slots up to MIN_BUFFER_SIZE before moving to next
            best_slot_idx = None
            for slot_idx in available_slots:
                slot = self.slots[slot_idx]
                if slot['count'] < MIN_BUFFER_SIZE:
                    best_slot_idx = slot_idx
                    break
            
            # If all slots have MIN_BUFFER_SIZE, just take the first available
            if best_slot_idx is None and available_slots:
                best_slot_idx = available_slots[0]
            
            # Assign to best slot
            if best_slot_idx is not None:
                slot = self.slots[best_slot_idx]
                
                slot['assigned'].append({
                    'name': presenter['name'],
                    'mode': presenter['mode'],
                    'enthusiasm': presenter['enthusiasm']
                })
                slot['count'] += 1
                
                self.assignments.append({
                    'name': presenter['name'],
                    'mode': presenter['mode'],
                    'day': slot['day'],
                    'time': slot['time'],
                    'slot_position': slot['count']
                })
                
                scheduled = True
            
            if not scheduled:
                self.unscheduled.append({
                    'name': presenter['name'],
                    'mode': presenter['mode'],
                    'available_thursday': ', '.join(presenter['thursday_slots']),
                    'available_friday': ', '.join(presenter['friday_slots'])
                })
        
        # Post-process: Reorder within each slot to group remotes together and avoid ending on remote
        self._reorder_slots_for_grouping()
    
    def _reorder_slots_for_grouping(self):
        """Reorder presenters within each slot: few in-person → remote → rest of in-person"""
        # Clear assignments to rebuild
        self.assignments = []
        
        for slot in self.slots:
            if slot['count'] == 0:
                continue
                
            # Separate remote and in-person presenters
            remote_presenters = [p for p in slot['assigned'] if p['mode'] == 'Remotely']
            in_person_presenters = [p for p in slot['assigned'] if p['mode'] == 'In-person']
            
            # Shuffle within each group for randomization
            random.shuffle(remote_presenters)
            random.shuffle(in_person_presenters)
            
            # Reorder based on the pattern: few in-person → remote → rest of in-person
            if len(in_person_presenters) > 0 and len(remote_presenters) > 0:
                # Calculate how many in-person to put at the start
                # Aim for roughly 1/3 of in-person presenters at start, minimum 2
                in_person_at_start = max(2, len(in_person_presenters) // 3)
                
                # Split in-person presenters
                in_person_start = in_person_presenters[:in_person_at_start]
                in_person_end = in_person_presenters[in_person_at_start:]
                
                # Reorder: some in-person → all remote → remaining in-person
                reordered = in_person_start + remote_presenters + in_person_end
            else:
                # If only one type, keep the shuffled order
                reordered = remote_presenters + in_person_presenters
            
            # Update slot assignments and rebuild assignment list
            slot['assigned'] = reordered
            for i, presenter in enumerate(reordered):
                self.assignments.append({
                    'name': presenter['name'],
                    'mode': presenter['mode'],
                    'day': slot['day'],
                    'time': slot['time'],
                    'slot_position': i + 1
                })
    
    def save_results(self):
        """Save the schedule to files"""
        import os
        os.makedirs('output', exist_ok=True)
        
        # Save assignments as CSV
        if self.assignments:
            assignments_df = pd.DataFrame(self.assignments)
            
            # Create a sort key for proper chronological ordering
            day_order = {"Thursday, Aug 7": 0, "Friday, Aug 8": 1}
            time_order = {
                "10:00am-11:30am": 0,
                "11:30am-1pm": 1,
                "1:00pm-3:30pm": 2,
                "After 3:30pm": 3
            }
            
            assignments_df['day_order'] = assignments_df['day'].map(day_order)
            assignments_df['time_order'] = assignments_df['time'].map(time_order)
            
            # Sort by day, time, then slot position
            assignments_df = assignments_df.sort_values(['day_order', 'time_order', 'slot_position'])
            
            # Drop the ordering columns before saving
            assignments_df = assignments_df.drop(['day_order', 'time_order'], axis=1)
            
            assignments_df.to_csv(OUTPUT_SCHEDULE, index=False)
            print(f"Schedule saved to {OUTPUT_SCHEDULE}")
        
        # Save markdown output
        self.save_markdown()
        print(f"Markdown schedule saved to {OUTPUT_MARKDOWN}")
        
        # Print summary
        self.print_summary()
    
    def save_markdown(self):
        """Save the schedule as a formatted markdown file"""
        with open(OUTPUT_MARKDOWN, 'w') as f:
            # Header
            f.write("# Final Week Presentation Schedule\n\n")
            f.write(f"Generated: {datetime.now().strftime('%B %d, %Y at %I:%M %p')}\n\n")
            
            # Summary
            total_scheduled = len(self.assignments)
            total_unscheduled = len(self.unscheduled)
            f.write("## Summary\n\n")
            f.write(f"- **Total Presenters**: {total_scheduled + total_unscheduled}\n")
            f.write(f"- **Successfully Scheduled**: {total_scheduled}\n")
            f.write(f"- **Could Not Schedule**: {total_unscheduled}\n")
            f.write(f"- **Time per Person**: {MINUTES_PER_PERSON} minutes\n\n")
            
            # Schedule by time blocks
            f.write("## Schedule by Time Blocks\n\n")
            
            current_day = None
            for slot in self.slots:
                if slot['count'] == 0:
                    continue
                    
                # Day header
                if slot['day'] != current_day:
                    current_day = slot['day']
                    f.write(f"### {current_day}\n\n")
                
                # Time slot header
                f.write(f"#### {slot['time']} ({slot['count']} presenters)\n\n")
                
                # Presenter list
                for i, person in enumerate(slot['assigned']):
                    name = person['name'] if person['name'] else "[No name - row 47]"
                    remote_suffix = " (Remote)" if person['mode'] == 'Remotely' else ""
                    f.write(f"{i+1}. {name}{remote_suffix}\n")
                
                f.write("\n")
            
            # Unscheduled section
            if self.unscheduled:
                f.write("## Unscheduled Presenters\n\n")
                f.write("The following presenters could not be scheduled due to constraints:\n\n")
                for person in self.unscheduled:
                    remote_suffix = " (Remote)" if person['mode'] == 'Remotely' else ""
                    f.write(f"- {person['name']}{remote_suffix}\n")
                    if person['available_thursday']:
                        f.write(f"  - Thursday availability: {person['available_thursday']}\n")
                    if person['available_friday']:
                        f.write(f"  - Friday availability: {person['available_friday']}\n")
                f.write("\n")
    
    def print_summary(self):
        """Print scheduling summary"""
        print("\n=== SCHEDULING SUMMARY ===")
        print(f"Total presenters: {len(self.assignments) + len(self.unscheduled)}")
        print(f"Successfully scheduled: {len(self.assignments)}")
        print(f"Could not schedule: {len(self.unscheduled)}")
        
        print("\n=== DETAILED SLOT BREAKDOWN ===")
        thursday_total = 0
        friday_total = 0
        
        for slot in self.slots:
            remote_count = sum(1 for p in slot['assigned'] if p['mode'] == 'Remotely')
            in_person_count = sum(1 for p in slot['assigned'] if p['mode'] == 'In-person')
            
            if slot['day'] == "Thursday, Aug 7":
                thursday_total += slot['count']
            else:
                friday_total += slot['count']
            
            print(f"\n{slot['day']} {slot['time']}:")
            print(f"  Total: {slot['count']} people (capacity: {slot['capacity']})")
            print(f"  Remote: {remote_count}, In-person: {in_person_count}")
            
            if slot['count'] > 0:
                # Show names
                print("  Presenters:")
                for i, person in enumerate(slot['assigned']):
                    name = person['name'] if person['name'] else "[No name - row 47]"
                    print(f"    {i+1}. {name} ({person['mode']})")
        
        print(f"\n=== DAY TOTALS ===")
        print(f"Thursday, Aug 7: {thursday_total} presenters")
        print(f"Friday, Aug 8: {friday_total} presenters")
        
        if self.unscheduled:
            print("\n=== UNSCHEDULED PRESENTERS ===")
            for person in self.unscheduled:
                print(f"- {person['name']} ({person['mode']})")
                print(f"  Thursday availability: {person['available_thursday']}")
                print(f"  Friday availability: {person['available_friday']}")


def main():
    """Run the scheduling process"""
    import sys
    import shutil
    
    # Check for --redo flag
    if '--redo' in sys.argv:
        if os.path.exists('output'):
            shutil.rmtree('output')
            print("Cleared previous output directory")
    
    # Check for --seed flag
    seed = None
    for i, arg in enumerate(sys.argv):
        if arg == '--seed' and i + 1 < len(sys.argv):
            seed = int(sys.argv[i + 1])
            random.seed(seed)
            print(f"Using random seed: {seed}")
            break
    
    # If no seed specified, use current time for randomness
    if seed is None:
        random.seed()
    
    scheduler = PresentationScheduler()
    
    print("Loading presentation data...")
    presenters = scheduler.load_data(INPUT_CSV)
    print(f"Found {len(presenters)} presenters")
    
    print("\nScheduling presentations...")
    scheduler.schedule_presenters(presenters)
    
    print("\nSaving results...")
    scheduler.save_results()
    
    print("\nScheduling complete!")


if __name__ == "__main__":
    main()