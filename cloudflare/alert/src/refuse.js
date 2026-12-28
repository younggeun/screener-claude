// 정해진 이유로 거절할 때. 그 밖의 오류는 500 으로만 나간다.
export class Refuse extends Error {
  constructor(status, message) { super(message); this.status = status; }
}
