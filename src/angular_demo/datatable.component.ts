import { CommonModule } from '@angular/common';
import { Component } from '@angular/core';

interface DataRow {
  id: number;
  userName: string;
  role: string;
  status: string;
}

@Component({
  selector: 'app-datatable',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './datatable.component.html',
  styleUrls: ['./datatable.component.css']
})
export class DataTableComponent {
  displayedColumns: string[] = ['id', 'user name', 'role', 'status'];

  rows: DataRow[] = [
    { id: 1, userName: 'alex', role: 'Admin', status: 'Active' },
    { id: 2, userName: 'sam', role: 'Editor', status: 'Active' },
    { id: 3, userName: 'alex', role: 'Viewer', status: 'Pending' },
    { id: 4, userName: 'mia', role: 'Editor', status: 'Inactive' },
    { id: 5, userName: 'sam', role: 'Viewer', status: 'Active' }
  ];

  selectedUserName: string | null = null;

  selectRow(row: DataRow): void {
    this.selectedUserName = row.userName;
  }

  isSelected(row: DataRow): boolean {
    return this.selectedUserName === row.userName;
  }

  clearSelection(): void {
    this.selectedUserName = null;
  }
}
