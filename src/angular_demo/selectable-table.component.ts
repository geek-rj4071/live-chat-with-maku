import { CommonModule } from '@angular/common';
import { Component } from '@angular/core';

interface TableRow {
  id: number;
  userName: string;
  role: string;
  status: string;
}

@Component({
  selector: 'app-selectable-table',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './selectable-table.component.html',
  styleUrls: ['./selectable-table.component.css']
})
export class SelectableTableComponent {
  rows: TableRow[] = [
    { id: 1, userName: 'alex', role: 'Admin', status: 'Active' },
    { id: 2, userName: 'sam', role: 'Editor', status: 'Active' },
    { id: 3, userName: 'alex', role: 'Viewer', status: 'Pending' },
    { id: 4, userName: 'mia', role: 'Editor', status: 'Inactive' },
    { id: 5, userName: 'sam', role: 'Viewer', status: 'Active' }
  ];

  selectedUserName: string | null = null;

  onRowSelect(row: TableRow): void {
    this.selectedUserName = row.userName;
  }

  isSelected(row: TableRow): boolean {
    return this.selectedUserName === row.userName;
  }

  clearSelection(): void {
    this.selectedUserName = null;
  }
}
